"""Subprocess helpers usable from QgsTask workers."""

import subprocess


class ProcessCanceledError(RuntimeError):
    """Raised when a subprocess is killed because its task was canceled."""


def run_cancellable(cmd, is_canceled, poll_interval=1.0, **kwargs):
    """Run a command like ``subprocess.run`` but kill it when the task is canceled.

    Parameters
    ----------
    cmd : list of str
        Command and arguments.
    is_canceled : callable
        Returns True when the calling task has been canceled.
    poll_interval : float
        Seconds between two cancellation checks.
    **kwargs
        Keyword arguments accepted by ``subprocess.run`` (``check`` and
        ``capture_output`` included).

    Returns
    -------
    subprocess.CompletedProcess
        Completed process with its return code and outputs.

    Raises
    ------
    ProcessCanceledError
        If the task is canceled while the process is running.
    subprocess.CalledProcessError
        If ``check`` is True and the process returns a non-zero code.
    """
    check = kwargs.pop("check", False)
    if kwargs.pop("capture_output", False):
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE

    with subprocess.Popen(cmd, **kwargs) as proc:
        while True:
            try:
                out, err = proc.communicate(timeout=poll_interval)
                break
            except subprocess.TimeoutExpired:
                if is_canceled():
                    proc.kill()
                    proc.communicate()
                    raise ProcessCanceledError(f"Canceled by user: {cmd[0]}") from None

    if check and proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
