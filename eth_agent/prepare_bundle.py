"""Expand the repository's existing B archive without executing its scripts."""
import argparse
from pathlib import Path
from zipfile import ZipFile
from .evidence import EvidenceError

def prepare(root=None, archive=None):
    root = Path(root or Path(__file__).resolve().parent).resolve()
    destination = root/'b_reproduction'
    if destination.exists():
        if not (destination/'experiment_manifest.json').is_file():
            raise EvidenceError('Incomplete B directory; inspect it before retrying extraction')
        return destination
    archive = Path(archive or root.parent/'b_reproduction.zip')
    if not archive.is_file(): raise EvidenceError('B archive not found: '+str(archive))
    with ZipFile(archive) as z:
        for entry in z.infolist():
            path = (root/entry.filename).resolve()
            if not path.is_relative_to(destination) or '\\' in entry.filename:
                raise EvidenceError('Unsafe B archive path: '+entry.filename)
            if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise EvidenceError('Archive symlinks are not supported')
        if 'b_reproduction/experiment_manifest.json' not in z.namelist():
            raise EvidenceError('Archive has no B manifest')
        z.extractall(root)
    return destination

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive'); args=p.parse_args()
    print('B bundle ready:',prepare(archive=args.archive))

if __name__=='__main__': main()
