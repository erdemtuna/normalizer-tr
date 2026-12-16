//! Cooperative cancellation and monotonic deadlines.
use super::NormalizeError;
use std::{
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    time::Instant,
};

/// Runtime-neutral cooperative control. Clones share the cancellation signal.
#[derive(Clone, Debug, Default)]
pub struct WorkControl {
    cancelled: Arc<AtomicBool>,
    deadline: Option<Instant>,
}

impl WorkControl {
    /// Construct control with an optional monotonic deadline.
    pub fn new(deadline: Option<Instant>) -> Self {
        Self {
            deadline,
            ..Self::default()
        }
    }
    /// Share this control's cancellation signal with a replacement deadline.
    ///
    /// Cancelling either control cancels both. Their deadlines are independent:
    /// `None` removes the deadline from the returned control only. An existing
    /// cancellation is preserved.
    #[must_use]
    pub fn with_deadline(&self, deadline: Option<Instant>) -> Self {
        Self {
            cancelled: Arc::clone(&self.cancelled),
            deadline,
        }
    }
    /// Cancel this control and all its clones.
    pub fn cancel(&self) {
        self.cancelled.store(true, Ordering::Relaxed);
    }
    /// Whether this control's shared signal has been explicitly cancelled.
    ///
    /// This is a snapshot, not a guarantee that future work can proceed. It does
    /// not report deadline expiry or synchronize access to other data. Cooperative
    /// checks still apply: an expired deadline produces
    /// [`NormalizeError::DeadlineExceeded`] while this returns `false`, and
    /// explicit cancellation produces [`NormalizeError::Cancelled`] even when the
    /// deadline has also expired.
    ///
    /// ```
    /// use normalizer_tr::WorkControl;
    ///
    /// let control = WorkControl::default();
    /// let shared = control.clone();
    /// assert!(!control.is_cancelled());
    /// shared.cancel();
    /// assert!(control.is_cancelled());
    /// ```
    #[must_use]
    #[inline]
    pub fn is_cancelled(&self) -> bool {
        self.cancelled.load(Ordering::Relaxed)
    }
    /// Explicit cancellation wins over an expired deadline.
    pub(crate) fn check(&self) -> Result<(), NormalizeError> {
        if self.is_cancelled() {
            Err(NormalizeError::Cancelled)
        } else if self
            .deadline
            .is_some_and(|deadline| Instant::now() >= deadline)
        {
            Err(NormalizeError::DeadlineExceeded)
        } else {
            Ok(())
        }
    }
}
