"""Bootstrap once using the writer secret, then start the read-only web process."""
import os
import sys
from storage import Store
from jobs import configure
from seed import seed_demo

if os.environ.get('BOOTSTRAP_DEMO') == 'true':
    store = Store.connect()
    try:
        store.migrate()
        configure(store)
        seed_demo(store)
    finally:
        store.close()
os.environ.pop('DATABASE_URL', None)
os.execv(sys.executable, [sys.executable, '-m', 'streamlit', 'run', 'webapp.py',
                         '--server.address=0.0.0.0', '--server.port=' + os.environ.get('PORT', '8501')])
