import base64
import logging
import os
import pathlib
import re
import stat
from urllib.parse import unquote


class OutputRangeUnavailable(OSError):
    pass


SENSITIVE_QUERY_PARAMS = frozenset({'message', 'access_token', 'token', 'ticket'})
QUERY_PAIR = re.compile(r'(?<![\w%.\-])([A-Za-z0-9_%.\-]+)=([^&\s\"\']+)')


def redact_pair(match):
    name = match.group(1)
    if unquote(name).lower() in SENSITIVE_QUERY_PARAMS:
        return f'{name}=[REDACTED]'
    return match.group(0)


def scrub(value):
    return QUERY_PAIR.sub(redact_pair, value)


class RedactFollowupFilter(logging.Filter):
    def filter(self, record):
        if isinstance(record.msg, str):
            record.msg = scrub(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(scrub(arg) if isinstance(arg, str) else arg for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: scrub(value) if isinstance(value, str) else value for key, value in record.args.items()}
        return True


def install_followup_redaction():
    for name in ('uvicorn.access', 'uvicorn.error'):
        logger = logging.getLogger(name)
        if not any(isinstance(item, RedactFollowupFilter) for item in logger.filters):
            logger.addFilter(RedactFollowupFilter())


def read_output_range_payload(log_dir, terminal_id, offset, length):
    if not isinstance(terminal_id, str) or not re.fullmatch(r'[a-f0-9]{8}', terminal_id):
        raise ValueError('Invalid terminal ID')
    if type(offset) is not int or type(length) is not int or offset < 0 or not 1 <= length <= 16384:
        raise ValueError('Invalid output byte range')
    payload = {'terminal_id': terminal_id, 'offset': offset, 'bytesRead': 0, 'dataBase64': ''}
    directory = os.open(log_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        try:
            descriptor = os.open(
                f'{terminal_id}.log',
                os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0),
                dir_fd=directory,
            )
        except FileNotFoundError as error:
            raise OutputRangeUnavailable('Terminal output is unavailable') from error
        with os.fdopen(descriptor, 'rb', closefd=True) as source:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                raise OSError('Terminal output is not a regular file')
            if offset > opened.st_size:
                raise OutputRangeUnavailable('Terminal output is truncated or unavailable')
            source.seek(offset)
            data = source.read(length)
            current = os.stat(f'{terminal_id}.log', dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
            raise OSError('Terminal output changed identity during the read')
        if current.st_size < offset + len(data):
            raise OutputRangeUnavailable('Terminal output changed during the read')
        payload.update(bytesRead=len(data), size=current.st_size, dataBase64=base64.b64encode(data).decode('ascii'))
        return payload
    finally:
        os.close(directory)


def install_byte_output_range():
    import asyncio
    from fastapi import Depends, HTTPException, Query
    from starlette.routing import Mount
    from cli_agent_orchestrator.api.main import app, TerminalId
    from cli_agent_orchestrator.security.auth import SCOPE_ADMIN, SCOPE_READ, SCOPE_WRITE, require_any_scope
    from cli_agent_orchestrator.services.terminal_service import TERMINAL_LOG_DIR, TERMINAL_RANGE_MAX_LENGTH

    path = '/terminals/{terminal_id}/output/range-bytes'
    if any(getattr(route, 'path', None) == path for route in app.routes):
        return

    @app.get(path)
    async def get_terminal_output_range_bytes(
        terminal_id: TerminalId,
        offset: int = Query(ge=0),
        length: int = Query(ge=1, le=TERMINAL_RANGE_MAX_LENGTH),
        _scopes: list[str] = Depends(require_any_scope(SCOPE_READ, SCOPE_WRITE, SCOPE_ADMIN)),
    ):
        try:
            return await asyncio.to_thread(read_output_range_payload, TERMINAL_LOG_DIR, terminal_id, offset, length)
        except ValueError as error:
            raise HTTPException(status_code=400, detail='Invalid output byte range') from error
        except OutputRangeUnavailable as error:
            raise HTTPException(status_code=409, detail='Terminal output is unavailable or truncated') from error
        except OSError as error:
            raise HTTPException(status_code=500, detail='Failed to read byte-exact output range') from error

    route = app.router.routes.pop()
    for index, existing in enumerate(app.router.routes):
        if isinstance(existing, Mount):
            app.router.routes.insert(index, route)
            break
    else:
        app.router.routes.append(route)


def main():
    install_followup_redaction()
    install_byte_output_range()
    from cli_agent_orchestrator.api.main import main as run_cao
    run_cao()


if __name__ == '__main__':
    main()
