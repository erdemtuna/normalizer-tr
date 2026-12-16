import dataclasses
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.common import PYTHON_CONSUMER, ROOT, RUST_CONSUMER, version
from scripts.release.artifacts import main
from scripts.release.consumers import CHECKOUT, ConsumerSources, PythonConsumer
from scripts.release.manifest import core_archive_name
from scripts.release.registry import (
    PUBLICATION_MAX_ATTEMPTS,
    PUBLICATION_RETRY_DELAY_SECONDS,
    verify_registry,
)
from scripts.release.registry import registry_consumer as unpatched_registry_consumer
from scripts.release.source import INSPECT_JOB, SourceProvenance

from .fixtures import http_error

VERSION = version()
SOURCE_RUN = "40506752379"
SOURCE_HEAD = "a" * 40
SOURCE_TAG = "v" + VERSION
SOURCE = SourceProvenance(SOURCE_RUN, SOURCE_HEAD, SOURCE_TAG)


def workflow_job(workflow: str, job: str) -> str:
    """Return one top-level job block from a workflow file."""
    return workflow.split(f"\n  {job}:\n", 1)[1].split("\n\n  ", 1)[0]


class PublicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.expected = [
            {"name": "first.whl", "sha256": "first"},
            {"name": "second.whl", "sha256": "second"},
        ]
        self.write_manifest()
        self.fetch = self.enterContext(patch("scripts.release.registry.fetch_json"))
        self.download = self.enterContext(patch("scripts.release.registry.download"))
        self.consume = self.enterContext(
            patch("scripts.release.registry.registry_consumer")
        )
        self.sleep = self.enterContext(patch("scripts.release.registry.time.sleep"))
        self.tree = self.tag_tree()
        self.extract = self.enterContext(
            patch(
                "scripts.release.registry.tag_tree",
                side_effect=lambda *_args: self.tree,
            )
        )
        self.log = self.enterContext(patch("sys.stderr", new_callable=io.StringIO))
        self.output_number = 0

    def tag_tree(self, release: str = VERSION, *, python: bool = True) -> Path:
        """Stand in for the extracted tag tree, with only its consumer paths."""
        tree = self.root / f"tag-{release}-{python}"
        (tree / RUST_CONSUMER).parent.mkdir(parents=True, exist_ok=True)
        (tree / "Cargo.toml").write_text(
            f'[package]\nversion = "{release}"\n', encoding="utf-8"
        )
        (tree / RUST_CONSUMER).write_text("// tagged\n", encoding="utf-8")
        if python:
            (tree / PYTHON_CONSUMER).parent.mkdir(parents=True, exist_ok=True)
            (tree / PYTHON_CONSUMER).write_text("# tagged\n", encoding="utf-8")
        return tree

    def write_manifest(self, **changes: Any) -> None:
        (self.root / "release-manifest.json").write_text(
            json.dumps(
                {
                    "version": VERSION,
                    "workflow_run_id": SOURCE_RUN,
                    "source_head": SOURCE_HEAD,
                    "python_artifacts": self.expected,
                    "core": {"name": core_archive_name(VERSION), "sha256": "core"},
                    **changes,
                }
            ),
            encoding="utf-8",
        )

    def metadata(
        self, rows: list[dict[str, str]] | None = None
    ) -> dict[str, list[dict[str, Any]]]:
        return {
            "urls": [
                {
                    "filename": row["name"],
                    "digests": {"sha256": row["sha256"]},
                    "url": "https://registry/" + row["name"],
                }
                for row in (self.expected if rows is None else rows)
            ]
        }

    def verify(
        self,
        *,
        wait: bool = True,
        registries: list[str] | None = None,
        source: SourceProvenance | None = None,
    ) -> None:
        self.output_number += 1
        self.output = self.root / str(self.output_number)
        verify_registry(
            self.root,
            registries or ["pypi"],
            self.output,
            wait_for_publication=wait,
            source=source,
        )

    def results(self) -> Any:
        return json.loads(
            (self.output / "registry-verification.json").read_text(encoding="utf-8")
        )["registries"]

    def test_complete_metadata_does_not_delay_or_repeat_work(self) -> None:
        self.fetch.return_value = self.metadata()
        self.verify()
        self.fetch.assert_called_once()
        self.sleep.assert_not_called()
        self.assertEqual(self.download.call_count, len(self.expected))
        self.consume.assert_called_once()
        self.assertEqual(self.results()["pypi"], {"status": "verified", "files": 2})

    def test_missing_release_and_partial_metadata_wait_before_work(self) -> None:
        missing = http_error(404)
        responses = iter([missing, self.metadata(self.expected[:1]), self.metadata()])

        def metadata_response(_url: str) -> object:
            self.download.assert_not_called()
            self.consume.assert_not_called()
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        self.fetch.side_effect = metadata_response
        self.verify()
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(
            self.sleep.call_args_list,
            [unittest.mock.call(PUBLICATION_RETRY_DELAY_SECONDS)] * 2,
        )
        self.assertIn("second.whl", self.log.getvalue())
        self.assertEqual(self.download.call_count, len(self.expected))
        self.consume.assert_called_once()

    def test_integrity_errors_never_wait_even_with_missing_files(self) -> None:
        for rows, message in (
            (self.expected[:1] * 2, "duplicate"),
            ([{"name": "unexpected.whl", "sha256": "first"}], "unexpected"),
            ([{"name": "first.whl", "sha256": "corrupt"}], "checksum"),
        ):
            with self.subTest(message=message):
                self.fetch.reset_mock()
                self.fetch.return_value = self.metadata(rows)
                with self.assertRaisesRegex(RuntimeError, "not all verified"):
                    self.verify()
                self.fetch.assert_called_once()
                self.assertIn(message, self.results()["pypi"]["error"])
                self.sleep.assert_not_called()
                self.download.assert_not_called()
                self.consume.assert_not_called()

    def test_default_verification_remains_fail_fast(self) -> None:
        for response, status in (
            (self.metadata([]), "failed"),
            (
                http_error(404),
                "not-published",
            ),
        ):
            with self.subTest(status=status):
                self.fetch.reset_mock()
                self.fetch.side_effect = (
                    response if isinstance(response, Exception) else None
                )
                self.fetch.return_value = response
                with self.assertRaisesRegex(RuntimeError, "not all verified"):
                    self.verify(wait=False)
                self.fetch.assert_called_once()
                self.sleep.assert_not_called()
                self.assertEqual(self.results()["pypi"]["status"], status)

    def test_exhausted_partial_metadata_preserves_other_registry_results(self) -> None:
        self.fetch.side_effect = [self.metadata(self.expected[:1])] * (
            PUBLICATION_MAX_ATTEMPTS
        ) + [{"version": {"checksum": "core"}}]
        with self.assertRaisesRegex(RuntimeError, "not all verified"):
            self.verify(registries=["pypi", "crates"])
        self.assertEqual(self.fetch.call_count, PUBLICATION_MAX_ATTEMPTS + 1)
        self.assertEqual(
            self.sleep.call_args_list,
            [unittest.mock.call(PUBLICATION_RETRY_DELAY_SECONDS)]
            * (PUBLICATION_MAX_ATTEMPTS - 1),
        )
        self.assertEqual(self.results()["pypi"]["status"], "failed")
        self.assertIn("second.whl", self.results()["pypi"]["error"])
        self.assertEqual(self.results()["crates"], {"status": "verified", "files": 1})
        self.download.assert_called_once()
        self.consume.assert_called_once()
        self.assertEqual(self.consume.call_args.args[0], "crates")

    def test_exhausted_missing_release_is_not_published(self) -> None:
        self.fetch.side_effect = http_error(404)
        with self.assertRaisesRegex(RuntimeError, "not all verified"):
            self.verify()
        self.assertEqual(self.fetch.call_count, PUBLICATION_MAX_ATTEMPTS)
        self.assertEqual(self.sleep.call_count, PUBLICATION_MAX_ATTEMPTS - 1)
        self.assertEqual(self.results()["pypi"]["status"], "not-published")
        self.download.assert_not_called()
        self.consume.assert_not_called()

    def test_other_metadata_failures_are_not_retried(self) -> None:
        failures = [http_error(code, "failure") for code in (403, 429, 500)] + [
            urllib.error.URLError("TLS handshake failed"),
            json.JSONDecodeError("invalid metadata", "", 0),
            RuntimeError("registry response read timed out"),
        ]
        for error in failures:
            with self.subTest(error=error):
                self.fetch.reset_mock()
                self.fetch.side_effect = error
                with self.assertRaisesRegex(RuntimeError, "not all verified"):
                    self.verify()
                self.fetch.assert_called_once()
                self.sleep.assert_not_called()
                self.assertEqual(self.results()["pypi"]["status"], "failed")
                self.download.assert_not_called()
                self.consume.assert_not_called()

    def test_download_and_consumer_failures_do_not_restart_admission(self) -> None:
        self.fetch.return_value = self.metadata()
        for target in (self.download, self.consume):
            with self.subTest(target=target):
                self.fetch.reset_mock()
                self.download.reset_mock(side_effect=True)
                self.consume.reset_mock(side_effect=True)
                target.side_effect = http_error(404)
                with self.assertRaisesRegex(RuntimeError, "not all verified"):
                    self.verify()
                self.fetch.assert_called_once()
                self.sleep.assert_not_called()
                self.assertEqual(self.results()["pypi"]["status"], "failed")

    def test_malformed_metadata_is_reported_without_waiting(self) -> None:
        malformed: tuple[object, ...] = (
            None,
            [],
            {},
            {"urls": None},
            {"urls": [None]},
            {"urls": [{"filename": "first.whl", "url": "https://registry"}]},
        )
        for metadata in malformed:
            with self.subTest(metadata=metadata):
                self.fetch.reset_mock()
                self.fetch.return_value = metadata
                with self.assertRaisesRegex(RuntimeError, "not all verified"):
                    self.verify()
                self.fetch.assert_called_once()
                self.sleep.assert_not_called()
                self.download.assert_not_called()
                self.consume.assert_not_called()
                self.assertIn("metadata", self.results()["pypi"]["error"])

    def test_waiting_requires_pypi(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "requires the PyPI"):
            self.verify(registries=["crates"])
        self.fetch.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unsafe_manifest_names_fail_before_any_network_or_output(self) -> None:
        for name in (
            "",
            ".",
            "..",
            ".hidden.whl",
            "../first.whl",
            "dist/first.whl",
            "/first.whl",
            "dist\\first.whl",
            "C:first.whl",
            "first.whl\x00",
            7,
        ):
            with self.subTest(name=name):
                self.write_manifest(python_artifacts=[{"name": name, "sha256": "x"}])
                with self.assertRaisesRegex(RuntimeError, "unsafe release manifest"):
                    self.verify(wait=False)
                self.fetch.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_unsupported_registry_fails_before_any_network_or_output(self) -> None:
        self.write_manifest(core={"name": "wrong.crate", "sha256": "core"})
        with self.assertRaisesRegex(RuntimeError, "unsupported registries: npm"):
            self.verify(wait=False, registries=["npm"])
        self.fetch.assert_not_called()
        self.download.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unimplemented_registry_fails_closed(self) -> None:
        with (
            patch("scripts.release.registry.REGISTRIES", ("pypi", "crates", "npm")),
            self.assertRaisesRegex(RuntimeError, "not all verified"),
        ):
            self.verify(wait=False, registries=["npm"])
        self.fetch.assert_not_called()
        self.download.assert_not_called()
        self.consume.assert_not_called()
        self.assertEqual(
            self.results()["npm"],
            {"status": "failed", "error": "no verifier for registry: npm"},
        )
        with self.assertRaisesRegex(RuntimeError, "no consumer for registry: npm"):
            unpatched_registry_consumer(
                "npm", self.root, {}, ConsumerSources(CHECKOUT, None, None)
            )

    def test_core_archive_name_must_match_the_release(self) -> None:
        for name in (
            "core.crate",
            "../normalizer-tr.crate",
            "normalizer-tr-0.0.0.crate",
        ):
            with self.subTest(name=name):
                self.write_manifest(core={"name": name, "sha256": "core"})
                with self.assertRaisesRegex(RuntimeError, "core archive name"):
                    self.verify(wait=False, registries=["crates"])
                self.fetch.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_source_provenance_is_checked_before_any_network(self) -> None:
        for source in (
            dataclasses.replace(SOURCE, run_id="1"),
            dataclasses.replace(SOURCE, head="b" * 40),
        ):
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(RuntimeError, "differs from the validated"),
            ):
                self.verify(wait=False, source=source)
            self.fetch.assert_not_called()
            self.assertFalse(self.output.exists())
        self.fetch.return_value = self.metadata()
        self.verify(wait=False, source=SOURCE)
        self.assertEqual(self.results()["pypi"], {"status": "verified", "files": 2})

    def test_source_consumers_come_from_the_validated_tag(self) -> None:
        self.fetch.side_effect = [self.metadata(), {"version": {"checksum": "core"}}]
        # The dispatch checkout may be any later version.
        with patch(
            "scripts.release.consumers.version",
            side_effect=lambda root: "99.0.0" if root == ROOT else version(root),
        ):
            self.verify(wait=False, registries=["pypi", "crates"], source=SOURCE)
        self.extract.assert_called_once()
        self.assertEqual(self.extract.call_args.args[0], SOURCE)
        consumers = self.consume.call_args.args[3]
        self.assertEqual(consumers.rust, self.tree / RUST_CONSUMER)
        self.assertEqual(
            consumers.python,
            PythonConsumer(
                "standalone", ("-I", str(self.tree / PYTHON_CONSUMER)), self.tree
            ),
        )
        report = json.loads(
            (self.output / "registry-verification.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            report["consumers"],
            {"origin": f"{SOURCE_TAG} at {SOURCE_HEAD}", "python": "standalone"},
        )
        self.assertEqual(
            {row["status"] for row in report["registries"].values()}, {"verified"}
        )

    def test_tag_versions_and_consumers_are_required_before_any_network(self) -> None:
        cases = (
            # A tag the manifest does not name fails before any extraction.
            ("v0.0.1", self.tree, "version differs from the validated", False),
            (SOURCE_TAG, self.tag_tree("0.0.1"), "is at version 0.0.1", True),
            (SOURCE_TAG, self.tag_tree(python=False), "installed-wheel", True),
        )
        for tag, tree, message, extracted in cases:
            self.tree = tree
            self.extract.reset_mock()
            with (
                self.subTest(tag=tag, tree=tree.name),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                # The checkout's matching consumers are never a fallback.
                self.verify(wait=False, source=dataclasses.replace(SOURCE, tag=tag))
            self.assertEqual(self.extract.called, extracted)
            self.fetch.assert_not_called()
            self.assertFalse(self.output.exists())

    def test_checkout_version_gates_verification_without_provenance(self) -> None:
        with (
            patch("scripts.release.consumers.version", return_value="99.0.0"),
            self.assertRaisesRegex(RuntimeError, "check out the release version"),
        ):
            self.verify(wait=False)
        self.fetch.assert_not_called()
        self.extract.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_cli_passes_source_provenance_together(self) -> None:
        arguments = [
            "release-artifacts",
            "registry",
            str(self.root),
            "--registry",
            "pypi",
            "--output",
            str(self.root / "out"),
        ]
        provenance = [
            "--source-run",
            SOURCE_RUN,
            "--source-head",
            SOURCE_HEAD,
            "--source-tag",
            SOURCE_TAG,
        ]
        partial = [
            provenance[:2],
            provenance[2:4],
            provenance[4:],
            provenance[:4],
            provenance[2:],
        ]
        for flags in partial:
            with (
                self.subTest(flags=flags),
                patch("sys.argv", arguments + flags),
                patch("scripts.release.artifacts.verify_registry") as verify,
                self.assertRaises(SystemExit),
            ):
                main()
            verify.assert_not_called()
        with (
            patch("sys.argv", arguments + provenance),
            patch("scripts.release.artifacts.verify_registry") as verify,
        ):
            main()
        self.assertEqual(verify.call_args.kwargs["source"], SOURCE)

    def test_cli_resolves_the_source_run(self) -> None:
        with (
            patch(
                "sys.argv",
                [
                    "release-artifacts",
                    "source-run",
                    "--run",
                    SOURCE_RUN,
                    "--repository",
                    "owner/repo",
                ],
            ),
            patch("scripts.release.artifacts.resolve_source_run") as resolve,
        ):
            main()
        resolve.assert_called_once_with(SOURCE_RUN, "owner/repo")

    def test_cli_passes_wait_flag_explicitly(self) -> None:
        with (
            patch(
                "sys.argv",
                [
                    "release-artifacts",
                    "registry",
                    str(self.root),
                    "--registry",
                    "pypi",
                    "--output",
                    str(self.root / "out"),
                    "--wait-for-publication",
                ],
            ),
            patch("scripts.release.artifacts.verify_registry") as verify,
        ):
            main()
        verify.assert_called_once_with(
            self.root.resolve(),
            ["pypi"],
            (self.root / "out").resolve(),
            wait_for_publication=True,
            source=None,
        )

    def test_workflow_waits_only_after_upload_and_isolates_recovery(self) -> None:
        workflow = (ROOT / ".github/workflows/release.yml").read_text()
        publish = workflow.split("\n  publish:", 1)[1].split(
            "\n  verify-published:", 1
        )[0]
        recovery = workflow.split("\n  verify-published:", 1)[1]
        self.assertIn("if: inputs.verify_run == ''", workflow)
        self.assertIn("if: inputs.verify_run == '' && inputs.publish", publish)
        self.assertIn("--registry pypi --wait-for-publication", publish)
        # Publication runs on the tag itself, whose checkout holds its consumers.
        self.assertNotIn("--source-", publish)
        self.assertIn("if: inputs.verify_run != ''", recovery)
        self.assertIn('"$PUBLISH" != "false"', recovery)
        self.assertIn("actions: read", recovery)
        self.assertIn("RUSTUP_HOME=$RUNNER_TEMP/normalizer-rustup", recovery)
        self.assertIn("components: rustfmt, clippy", recovery)
        self.assertNotIn("id-token", recovery)
        self.assertNotIn("pypa/gh-action-pypi-publish", recovery)
        self.assertNotIn("--wait-for-publication", recovery)

    def test_recovery_downloads_only_a_validated_source_run(self) -> None:
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        header, *steps = workflow_job(workflow, "verify-published").split("\n      - ")

        def step(marker: str) -> int:
            (index,) = [i for i, text in enumerate(steps) if marker in text]
            return index

        checkout = step("actions/checkout@")
        self.assertIn("fetch-depth: 0", steps[checkout])
        self.assertIn("persist-credentials: false", steps[checkout])
        self.assertNotIn("ref:", steps[checkout])
        self.assertNotRegex(
            "\n".join(steps), r"git\s+(fetch|checkout|switch|worktree|clone)"
        )
        validate = step("artifacts source-run --run")
        download = step("actions/download-artifact@")
        verify = step("artifacts registry verified")
        self.assertLess(validate, download)
        self.assertLess(download, verify)
        self.assertIn("id: source", steps[validate])
        self.assertIn(
            "artifact-ids: ${{ steps.source.outputs.artifact-id }}", steps[download]
        )
        self.assertIn("run-id: ${{ steps.source.outputs.run-id }}", steps[download])
        # Without the token, the pinned action searches the current run instead.
        self.assertIn("github-token: ${{ github.token }}", steps[download])
        self.assertNotIn("inputs.", steps[download])
        self.assertIn("SOURCE_RUN: ${{ steps.source.outputs.run-id }}", steps[verify])
        self.assertIn("SOURCE_HEAD: ${{ steps.source.outputs.head }}", steps[verify])
        self.assertIn("SOURCE_TAG: ${{ steps.source.outputs.tag }}", steps[verify])
        self.assertIn(
            '--source-run "$SOURCE_RUN" --source-head "$SOURCE_HEAD"'
            ' --source-tag "$SOURCE_TAG"',
            steps[verify],
        )
        readers = [text for text in steps if "inputs.verify_run" in text]
        self.assertEqual(readers, [steps[0], steps[validate]])
        self.assertNotIn("gh run download", workflow)
        self.assertIn("actions: read", header)
        self.assertNotIn("environment:", header)
        self.assertTrue(
            workflow_job(workflow, "inspect").startswith(f"    name: {INSPECT_JOB}\n")
        )
        # Recovery queries archived runs for this literal artifact name.
        for job in ("inspect", "publish"):
            with self.subTest(artifact_job=job):
                self.assertIn(
                    "\n          name: verified-release\n", workflow_job(workflow, job)
                )
        for job in ("preflight", "wheels", "source", "inspect", "publish"):
            with self.subTest(job=job):
                block = workflow_job(workflow, job)
                self.assertNotIn("run-id:", block)
                self.assertNotIn("github-token:", block)
