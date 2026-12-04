import logging
import re
from urllib.parse import unquote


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


def main():
    install_followup_redaction()
    from cli_agent_orchestrator.api.main import main as run_cao
    run_cao()


if __name__ == '__main__':
    main()
