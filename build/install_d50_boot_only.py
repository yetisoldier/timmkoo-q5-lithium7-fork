#!/usr/bin/env python3
"""One-target operator for a pre-reviewed Q5 Mint D50 boot image. Never reboots or wipes."""
import argparse
import dataclasses
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

N=0x1000000
BASE='510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2'
PKGS=('com.audiobookshelf.app','io.github.mattpvaughn.chronicle','com.apple.android.music','tv.plex.labs.plexamp')

def digest(x): return hashlib.sha256(x).hexdigest()

def bound_image(blob):
    if len(blob)!=N or not blob.startswith(b'ANDROID!'):
        raise RuntimeError('Unexpected boot image size or magic')
    return digest(blob)

@dataclasses.dataclass(frozen=True)
class Device:
    serial: str
    usb_port: str
    def cmd(self,*args,t=30):
        return subprocess.run(['adb','-s',self.serial,*args],check=True,timeout=t,stdout=subprocess.PIPE).stdout
    def shell(self,command): return self.cmd('shell',command).decode().strip()
    def identify(self):
        rows=subprocess.check_output(['adb','devices','-l'],text=True,timeout=8).splitlines()
        devices=[x.split() for x in rows if x.strip() and not x.startswith('List of devices')]
        if len(devices)!=1 or devices[0][:2]!=[self.serial,'recovery'] or 'usb:'+self.usb_port not in devices[0][2:]:
            raise RuntimeError('Expected the one pinned USB unit in recovery')
        if self.shell('getprop ro.twrp.version')!='3.6.0_9-0' or self.shell('getprop ro.board.platform')!='mt6582' or 'uid=0(root)' not in self.shell('id'):
            raise RuntimeError('Unexpected recovery identity or privilege')
        rows=self.shell('cat /proc/dumchar_info')
        for name,(size,start) in {'bootimg':(N,0x1d80000),'logo':(0x300000,0x4400000),'android':(0x33400000,0x5100000)}.items():
            m=re.search(r'^'+name+r'\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s',rows,re.M)
            if not m or tuple(int(x,16) for x in m.groups())!=(size,start):
                raise RuntimeError(f'Unexpected partition mapping for {name}')
        writable=self.shell('test -c /dev/bootimg && test -w /dev/bootimg && printf ready')
        if writable!='ready': raise RuntimeError('Unexpected BOOTIMG device node')
    def read_boot(self): return self.cmd('exec-out','dd if=/dev/bootimg bs=4096 count=4096 2>/dev/null',t=180)
    def fingerprint(self):
        return self.shell('sha256sum /data/system/packages.xml && for key in /data/misc/vold/expand_*.key; do if [ -f "$key" ]; then sha256sum "$key" || exit 1; fi; done')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial',required=True); p.add_argument('--usb-port',required=True)
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--approved-sha256',required=True)
    p.add_argument('--backup',type=Path,required=True)
    p.add_argument('--write',action='store_true',help='Opt in to writing exactly one boot partition; default is read-only')
    a=p.parse_args()
    if sys.flags.optimize: raise RuntimeError('Python optimisation is not supported')
    os.umask(0o077)
    if not re.fullmatch(r'[0-9a-f]{64}',a.approved_sha256) or a.approved_sha256==BASE: raise RuntimeError('Need reviewed D50 digest')
    intended=a.candidate.read_bytes()
    if bound_image(a.base.read_bytes())!=BASE or bound_image(intended)!=a.approved_sha256: raise RuntimeError('Baseline or candidate digest mismatch')
    d=Device(a.serial,a.usb_port)
    d.identify()
    baseline=d.read_boot()
    if bound_image(baseline)!=BASE: raise RuntimeError('Live BOOTIMG differs from the installed v1.0.5 baseline')
    if a.backup.exists():
        if a.backup.read_bytes()!=baseline: raise RuntimeError('Refusing to replace an existing different backup')
    else:
        with a.backup.open('xb') as f:
            f.write(baseline); f.flush(); os.fsync(f.fileno())
    print('Live BOOTIMG read in full and verified against immutable local rollback.',flush=True)
    if not a.write: return
    d.shell('twrp mount data')
    before=d.fingerprint()
    if not re.match(r'[0-9a-f]{64}\s+/data/system/packages.xml',before): raise RuntimeError('Package fingerprint unavailable')
    remote=d.shell('mktemp -d /tmp/q5-d50.XXXXXX')
    if not re.fullmatch(r'/tmp/q5-d50\.[a-zA-Z0-9]{6}',remote): raise RuntimeError('Unexpected RAM staging path')
    path=remote+'/boot.img'
    try:
        d.cmd('push',str(a.candidate),path,t=145)
        if d.shell('sha256sum '+path).split()[0]!=a.approved_sha256: raise RuntimeError('Recovery RAM stage checksum mismatch')
        d.identify()
        print('Writing BOOTIMG only (16 MiB); no other flash or wipe commands.',flush=True)
        d.cmd('shell',f'dd if={path} of=/dev/bootimg bs=4096 count=4096 && sync',t=180)
        if bound_image(d.read_boot())!=a.approved_sha256: raise RuntimeError('Full BOOTIMG readback mismatch; keep recovery open')
        if d.fingerprint()!=before: raise RuntimeError('Package or adopted-storage fingerprint changed; keep recovery open')
        print('Verified D50 full BOOTIMG readback and unchanged userdata fingerprints; no reboot performed.',flush=True)
    finally:
        d.shell('rm -f '+path+' && rmdir '+remote)

if __name__=='__main__': main()
