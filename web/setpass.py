"""Set the PHD Gatlin passphrase for this PC (stored as a salted PBKDF2 hash in PHD_HOME/pass.json)."""
import getpass, importlib.util, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("phd_server", os.path.join(HERE, "phd_server.py")); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
p = os.environ.get("PHD_NEW_PASS") or getpass.getpass("New PHD Gatlin passphrase (12+ characters): ")
if len(p) < 12: sys.exit("Use at least 12 characters.")
if not os.environ.get("PHD_NEW_PASS") and getpass.getpass("Again: ") != p: sys.exit("They don't match.")
os.makedirs(S.HOME, exist_ok=True)
f = os.path.join(S.HOME, "pass.json"); json.dump(S.hash_pass(p), open(f, "w"))
try: os.chmod(f, 0o600)
except OSError: pass
print("Saved.")
