"""Read a user-owned credential file without exposing its value to child commands."""
import os
from pathlib import Path
import stat


class CredentialError(RuntimeError):pass


def load_key(path):
    path=Path(path).expanduser()
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    except OSError:raise CredentialError('Add your OpenAI project key to the private key file before connecting.') from None
    with os.fdopen(fd) as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1:
            raise CredentialError('The key file must be an owned regular file with permissions 600.')
        text=stream.read(16385)
    if len(text)>16384:raise CredentialError('The key file is unexpectedly large.')
    keys=[line.split('=',1)[1].strip().strip('"\'') for line in text.splitlines() if line.startswith('OPENAI_API_KEY=')]
    if len(keys)!=1 or not keys[0] or any(c.isspace() for c in keys[0]):
        raise CredentialError('Add one OPENAI_API_KEY assignment to the private key file.')
    return keys[0]
