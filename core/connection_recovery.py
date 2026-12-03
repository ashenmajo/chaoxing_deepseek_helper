"""Recovery helpers for local transports; remote site requests keep their proxies."""
import asyncio
import logging


class BrowserDisconnected(ConnectionError):
    """The browser control transport needs to be attached again."""


def is_connection_error(error):
    if isinstance(error, (BrowserDisconnected, ConnectionResetError,
                          ConnectionAbortedError, BrokenPipeError)):
        return True
    message = str(error).lower()
    return any(marker in message for marker in (
        'econnreset', 'econnrefused', 'socket hang up', 'connection reset',
        'connection closed while reading from the driver', 'connection closed',
        'browser has been closed', 'browser disconnected', 'websocket error',
        'winerror 10054', 'winerror 10053',
    ))


def install_loop_exception_handler(loop=None):
    """Handle only CPython's Windows shutdown callback reset, not task failures."""
    loop = loop or asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    if getattr(previous, '_handles_proactor_reset', False) is True:
        return

    def handler(event_loop, context):
        error = context.get('exception')
        callback = getattr(context.get('handle'), '_callback', None)
        callback_name = getattr(callback, '__qualname__', '')
        if (isinstance(error, ConnectionResetError) and
                callback_name.endswith('_ProactorBasePipeTransport._call_connection_lost')):
            logging.getLogger(__name__).debug('Windows transport reset during connection cleanup: %s', error)
            return
        if previous:
            previous(event_loop, context)
        else:
            event_loop.default_exception_handler(context)

    handler._handles_proactor_reset = True
    loop.set_exception_handler(handler)
