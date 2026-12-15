# SPDX-License-Identifier: Apache-2.0
"""
Add-ons: more of vts, kept encrypted in vts/addons.bin and opened only
with their key.

The file holds a random data key, sealed with a key made from a long
master key (scrypt), and the add-on itself sealed with the data key
(AES-GCM): its code, its name, what it needs. Once opened, the data key
is sealed again with a passphrase of the owner's choosing, in vts' data
folder, with the add-on's own settings (sealed too); the passphrase opens
it from then on, the master key when the passphrase is forgotten.

Nothing of an add-on is written anywhere unsealed, and nothing says what
it is without the key.
"""

import base64
import hashlib
import json
import os
import secrets
import types
import zlib

from vts import platform

FORMAT = 1
LOCAL = "addon-key.json"
# scrypt: 16 MiB, some 50 ms a try
_N, _R, _P = 1 << 14, 8, 1
MAX_FILE = 8 << 20


class AddonError(Exception):
    """an add-on's file is broken, or can't be written"""


def bundled_path():
    """the add-ons' file that comes with vts (VTS_ADDONS: another, for the
    tests)"""
    return os.environ.get("VTS_ADDONS") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "addons.bin")


def local_path():
    d = platform.data_dir()
    return os.path.join(d, LOCAL) if d else None


def _b64(b):
    return base64.b64encode(b).decode()


def _unb64(s):
    return base64.b64decode(s.encode(), validate=True)


def derive(secret, salt, n=_N):
    """a 32-byte key from @secret (text)"""
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=n, r=_R,
                          p=_P, maxmem=64 << 20, dklen=32)


def seal(key, data, aad=b"vts"):
    from Crypto.Cipher import AES
    nonce = secrets.token_bytes(12)
    c = AES.new(key, AES.MODE_GCM, nonce=nonce)
    c.update(aad)
    body, tag = c.encrypt_and_digest(data)
    return nonce + body + tag


def unseal(key, blob, aad=b"vts"):
    """@blob opened with @key; None if the key is not its"""
    from Crypto.Cipher import AES
    if len(blob) < 28:
        return None
    c = AES.new(key, AES.MODE_GCM, nonce=blob[:12])
    c.update(aad)
    try:
        return c.decrypt_and_verify(blob[12:-16], blob[-16:])
    except ValueError:
        return None


def _read_json(path):
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_FILE + 1)
    except OSError:
        return None
    if len(data) > MAX_FILE:
        return None
    try:
        d = json.loads(data)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _open_key(d, secret):
    """the data key sealed in @d ({"salt", "n", "key"}) with @secret"""
    try:
        salt = _unb64(d["salt"])
        n = int(d.get("n", _N))
        sealed = _unb64(d["key"])
    except (KeyError, TypeError, ValueError):
        return None
    if n not in (1 << 10, 1 << 12, 1 << 14, 1 << 15) or len(salt) < 16:
        return None
    try:
        return unseal(derive(secret, salt, n), sealed)
    except ValueError:
        return None


def pack(payload, master, n=_N):
    """the file of @payload (a dict: name, code...) sealed for @master"""
    salt = secrets.token_bytes(16)
    data_key = secrets.token_bytes(32)
    body = zlib.compress(json.dumps(payload).encode(), 9)
    return json.dumps({
        "format": FORMAT, "salt": _b64(salt), "n": n,
        "key": _b64(seal(derive(master, salt, n), data_key)),
        "data": _b64(seal(data_key, body, b"data"))}).encode() + b"\n"


def repack(old, payload, master):
    """the file @old (bytes) with @payload instead, the same data key (the
    passphrases chosen with it go on opening it)"""
    d = json.loads(old)
    data_key = _open_key(d, master)
    if data_key is None:
        raise AddonError("not its master key")
    body = zlib.compress(json.dumps(payload).encode(), 9)
    d["data"] = _b64(seal(data_key, body, b"data"))
    return json.dumps(d).encode() + b"\n"


def read_payload(d, data_key):
    """the add-on in @d opened with @data_key, or None"""
    try:
        body = unseal(data_key, _unb64(d["data"]), b"data")
    except (KeyError, TypeError, ValueError):
        return None
    if body is None:
        return None
    try:
        payload = json.loads(zlib.decompress(body))
    except (zlib.error, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


class Opened:
    """an add-on opened: its data key, what it is, its own settings"""

    def __init__(self, data_key, payload, local):
        self.data_key = data_key
        self.payload = payload
        self._local = local  # what LOCAL holds, or None
        self.settings = {}
        if local and local.get("settings"):
            try:
                raw = unseal(data_key, _unb64(local["settings"]),
                             b"settings")
                got = json.loads(raw) if raw else {}
                if isinstance(got, dict):
                    self.settings = got
            except (TypeError, ValueError):
                pass

    @property
    def has_passphrase(self):
        return bool(self._local)

    def _write(self):
        path = local_path()
        if not path:
            raise AddonError("no data folder")
        data = json.dumps(self._local).encode()
        try:
            platform.mkdirs(os.path.dirname(path))
            platform.write_atomic(path, data)
        except OSError as e:
            raise AddonError(f"{path}: {e.strerror}") from None

    def set_passphrase(self, phrase):
        """@phrase opens it from now on (the master key still does)"""
        salt = secrets.token_bytes(16)
        local = dict(self._local or {})
        local.update(salt=_b64(salt), n=_N,
                     key=_b64(seal(derive(phrase, salt), self.data_key)))
        self._local = local
        self.save_settings()

    def save_settings(self):
        if not self._local:
            return
        self._local["settings"] = _b64(seal(
            self.data_key, json.dumps(self.settings).encode(), b"settings"))
        self._write()

    def load(self):
        """its code run: what its "main" module makes of @self (setup)"""
        code = self.payload.get("code")
        if not isinstance(code, dict) or not isinstance(code.get("main"),
                                                        str):
            raise AddonError("no code")
        mod = types.ModuleType("vts_addon")
        mod.__dict__["ADDON"] = self
        exec(compile(code["main"], "<add-on>", "exec"), mod.__dict__)
        return mod.setup(self)


def open_with(secret):
    """
    the add-on @secret opens: (Opened, True) if it is the passphrase,
    (Opened, False) if it is the master key, else None
    """
    secret = (secret or "").strip()
    if not secret:
        return None
    d = _read_json(bundled_path())
    if not d or d.get("format") != FORMAT:
        return None
    path = local_path()
    local = _read_json(path) if path else None
    if local:
        key = _open_key(local, secret)
        if key is not None:
            payload = read_payload(d, key)
            if payload is not None:
                return Opened(key, payload, local), True
    key = _open_key(d, secret)
    if key is None:
        return None
    payload = read_payload(d, key)
    if payload is None:
        return None
    return Opened(key, payload, local), False


# --- making the file: python -m vts.addons new|pack|unpack FOLDER ----------
# A folder holds an add-on: main.py (its code, with setup(opened)) and
# addon.json (what else it carries). The master key is asked for, or taken
# from VTS_ADDON_KEY.


def _folder_payload(folder):
    with open(os.path.join(folder, "main.py"), encoding="utf-8") as f:
        code = f.read()
    meta = {}
    path = os.path.join(folder, "addon.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
    return dict(meta, code={"main": code})


def _master(new=False):
    key = os.environ.get("VTS_ADDON_KEY")
    if key:
        return key
    if new:
        # 5 groups of 6 of 32 letters and digits: 150 bits
        abc = "abcdefghijkmnpqrstuvwxyz23456789"
        return "-".join("".join(secrets.choice(abc) for _ in range(6))
                        for _ in range(5))
    import getpass
    return getpass.getpass("master key: ")


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] not in ("new", "pack", "unpack"):
        print("usage: python -m vts.addons new|pack|unpack FOLDER",
              file=sys.stderr)
        return 2
    what, folder = argv
    out = bundled_path()
    if what == "new":
        master = _master(new=True)
        with open(out, "wb") as f:
            f.write(pack(_folder_payload(folder), master))
        if not os.environ.get("VTS_ADDON_KEY"):
            print(f"master key: {master}")
        return 0
    master = _master()
    with open(out, "rb") as f:
        old = f.read()
    if what == "pack":
        try:
            new = repack(old, _folder_payload(folder), master)
        except AddonError as e:
            print(e, file=sys.stderr)
            return 1
        with open(out, "wb") as f:
            f.write(new)
        return 0
    d = json.loads(old)
    key = _open_key(d, master)
    payload = read_payload(d, key) if key else None
    if payload is None:
        print("not its master key", file=sys.stderr)
        return 1
    os.makedirs(folder, exist_ok=True)
    code = payload.pop("code")
    with open(os.path.join(folder, "main.py"), "w", encoding="utf-8") as f:
        f.write(code["main"])
    with open(os.path.join(folder, "addon.json"), "w",
              encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
