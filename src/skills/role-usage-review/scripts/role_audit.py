import logging
import time
import uuid
import datetime
import json
import os

def audit(service, status, started, trace):
    logging.getLogger("role").log(logging.ERROR if status >= 400 else logging.INFO, json.dumps(dict(
        timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        level="ERROR" if status >= 400 else "INFO", message="command finished",
        service=os.path.basename(service), env="local", trace_id=trace, request_id=trace,
        user_id=None, status_code=status, duration_ms=round((time.monotonic()-started)*1000))))
