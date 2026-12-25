"""
# logger_config.py
author: Daisy Jane @gnitemouse

Sets up logging for every module, and stops a build that can't go on.

USING IT

        from logger_config import logger_setup, abort_build
        logger = logger_setup(__name__)
        logger.info('...')

    To see more or less in the Script Editor:

        from logger_config import set_level, reset_levels, TRACE
        set_level(logging.WARNING)             # only problems
        set_level(TRACE, 'rig_tail_fk')        # everything from one module
        reset_levels()                         # one level for all again

THE LEVELS

    WARNING  something is wrong, and the build goes on
    INFO     the phases of a build, and each rig part
    DEBUG    the steps of a phase
    TRACE    single nodes and values

THINGS TO WATCH FOR

    Logging a message never stops a build, however bad it is. If the build
    can't go on, call abort_build. It logs the message and raises
    RigTailBuildError, which the caller can catch.

    TRACE is a level of this module. Use logger.trace.

Functions:
    logger_setup: a module's logger
    set_level: change how much is logged, for all modules or one
    reset_levels: remove the levels of single modules
    abort_build: log a message and stop the build
    RigTailBuildError: the error that abort_build raises
"""

import logging

# Detail below DEBUG. Routine build steps sit at DEBUG; the per-node
# dumps that are only useful when tracing one function sit here.
TRACE = 5
logging.addLevelName(TRACE, 'TRACE')

# Parent logger. Module loggers are children of this, so setting a level
# here applies to all of them unless a module overrides it.
ROOT = 'rig_tail'


class RigTailBuildError(RuntimeError):
    """
    The build cannot continue.

    Not a SystemExit, which 'except Exception' doesn't catch, so the
    caller's cleanup would be skipped.
    """


def _trace(self, message, *args, **kwargs):
    """logger.trace(...) - detail below DEBUG."""
    if self.isEnabledFor(TRACE):
        self._log(TRACE, message, args, **kwargs)


logging.Logger.trace = _trace


def _configure_root():
    """Attach the one handler to the shared parent logger, once."""
    root = logging.getLogger(ROOT)
    if not root.handlers:
        root.setLevel(logging.INFO)
        root.propagate = False       # do not double-print through Maya's root
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter('%(levelname)s: %(funcName)s: %(message)s'))
        root.addHandler(handler)
    return root


def logger_setup(name=__name__):
    """
    Get this module's logger.

    Arguments:
        name (str): Module name, normally __name__

    Return:
        logging.Logger: Child of the shared 'rig_tail' logger
    """
    _configure_root()
    return logging.getLogger(f'{ROOT}.{name}')


def set_level(level, module=None):
    """
    Set logging verbosity.

    Arguments:
        level (int): logging.WARNING / INFO / DEBUG, or TRACE
        module (str): Single module to change (e.g. 'rig_tail_fk'), or
            None for every Rig Tail module

    Return:
        logging.Logger: The logger whose level was set
    """
    logger = logging.getLogger(f'{ROOT}.{module}' if module else ROOT)
    logger.setLevel(level)
    return logger


def reset_levels():
    """
    Clear per-module level overrides so every module follows the parent
    again. Module loggers set to NOTSET inherit the parent's level.
    """
    prefix = f'{ROOT}.'
    for name in list(logging.root.manager.loggerDict):
        if name.startswith(prefix):
            logging.getLogger(name).setLevel(logging.NOTSET)


def abort_build(logger, message):
    """
    Report that the build cannot continue, then stop it.

    Use where carrying on would produce a rig that is wrong rather than
    merely incomplete. Everything recoverable should log and return
    instead, leaving the caller to decide.

    Arguments:
        logger (logging.Logger): Reporting module's logger
        message (str): What went wrong, naming the rig part or node

    Raises:
        RigTailBuildError: Always
    """
    logger.error(message)
    raise RigTailBuildError(message)
