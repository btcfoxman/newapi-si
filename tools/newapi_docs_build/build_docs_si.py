#!/usr/bin/env python3
"""Dispatch the independent NewAPIs docs build on GitHub Actions."""
import argparse
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--push', action='store_true', help='Publish validated docs to GitHub and Mintlify')
parser.add_argument('--source-ref', default='main', help='newapi-si source commit, tag or branch')
args = parser.parse_args()
subprocess.run([
    'gh', 'workflow', 'run', 'production-docker.yml',
    '--repo', 'btcfoxman/newapi-si-docs', '--ref', 'main',
    '-f', 'source_ref=' + args.source_ref,
    '-f', 'publish=' + str(args.push).lower(),
], check=True)
print('Build: https://github.com/btcfoxman/newapi-si-docs/actions')
print('Publication: ' + ('https://docs.newapi.si' if args.push else 'validated artifact only'))
