#!/usr/bin/env python3
"""Generate opaque session and turn identities without storing any state."""
import argparse
from datetime import datetime, timezone
from uuid import uuid4

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('kind', choices=['session', 'turn'])
args = p.parse_args()
if args.kind == 'session':
    print(datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') + '#' + str(uuid4()))
else:
    print(uuid4())
