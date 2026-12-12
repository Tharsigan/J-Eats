"""gunicorn settings for production:  gunicorn -c gunicorn.conf.py wsgi:app

Threads, not processes, carry the load: every open live-notification stream
(Server-Sent Events) holds one thread for up to NOTIFY_STREAM_SECONDS, so the
sync worker (one request at a time, killed after 30 s) cannot serve them.

Two worker processes x WEB_THREADS threads. A stream no longer holds a
database connection while it waits, so threads are cheap; MariaDB's
max_connections only has to cover requests that are actually running.

The background jobs and the email sender are NOT started here. Run them as
their own processes (see Procfile): `python background.py`, `python mailer.py`.
"""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"
workers = int(os.getenv("WEB_WORKERS", "2"))
worker_class = "gthread"
threads = int(os.getenv("WEB_THREADS", "150"))
# A stream sends a keep-alive every 15 s, so 120 s only stops a worker that is truly stuck.
timeout = int(os.getenv("WEB_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5
# Access log without query strings: stream tickets travel in the query string.
accesslog = "-"
access_log_format = '%(h)s "%(m)s %(U)s %(H)s" %(s)s %(B)s %(M)sms'
errorlog = "-"
# Trust X-Forwarded-* only through Flask's ProxyFix (PROXY_FIX_HOPS), not gunicorn.
forwarded_allow_ips = "127.0.0.1"
