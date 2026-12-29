from pathlib import Path
import struct,zlib,hashlib,json,tarfile
import sys
base=Path(sys.argv[1]).resolve()
p=next((base/'images').glob('*factory.bin')); b=p.read_bytes()
h=struct.unpack('>10I',b[:40]); assert h[0]==0xd00dfeed and h[1]<=len(b)
s=b[h[2]:h[2]+h[9]];ss=b[h[3]:h[3]+h[8]];i=0;stack=[];payloads={};hashes={}
while i<len(s):
 t=struct.unpack_from('>I',s,i)[0];i+=4
 if t==1:
  e=s.index(0,i);stack.append(s[i:e].decode());i=(e+4)&~3
 elif t==2:stack.pop()
 elif t==3:
  n,o=struct.unpack_from('>II',s,i);i+=8;name=ss[o:ss.index(0,o)].decode();v=s[i:i+n];i=(i+n+3)&~3
  if name=='data':payloads[stack[-1]]=v
  if name=='value' and stack[-1].startswith('hash'):hashes[stack[-2]]=int.from_bytes(v,'big')
 elif t==9:break
 else:assert t==4
for k,v in payloads.items(): assert zlib.crc32(v)==hashes[k],k
ubi=payloads['ubi']; size=262144;vols={};ec=vid=0
for pos in range(0,len(ubi),size):
 peb=ubi[pos:pos+size]
 if peb[:4]!=b'UBI#':continue
 assert ((zlib.crc32(peb[:60])^0xffffffff)&0xffffffff)==int.from_bytes(peb[60:64],'big');ec+=1
 vo,do=struct.unpack_from('>II',peb,16);v=peb[vo:vo+64]
 if v[:4]!=b'UBI!':continue
 assert ((zlib.crc32(v[:60])^0xffffffff)&0xffffffff)==int.from_bytes(v[60:64],'big');vid+=1
 vol,lnum=struct.unpack_from('>II',v,8)
 if vol<0x7fffffff:vols.setdefault(vol,{})[lnum]=peb[do:]
root=b''.join(v for _,v in sorted(vols[1].items()));assert root[:4]==b'hsqs'
used=struct.unpack_from('<Q',root,40)[0];root=root[:used]
with tarfile.open(next((base/'images').glob('*sysupgrade.bin'))) as tar:
 members=tar.getnames();r=tar.extractfile(next(x for x in members if x.endswith('/root'))).read()
 assert r[:used]==root, 'factory/sysupgrade rootfs mismatch'
 k=tar.extractfile(next(x for x in members if x.endswith('/kernel'))).read()
 uk=b''.join(v for _,v in sorted(vols[0].items()))
 assert uk[:len(k)]==k, 'factory/sysupgrade kernel mismatch'
layout=vols[2147479551][0]
names=[]
for n in range(3):
 entry=layout[n*172:(n+1)*172]
 assert ((zlib.crc32(entry[:168])^0xffffffff)&0xffffffff)==int.from_bytes(entry[168:172],'big')
 names.append(entry[16:144].split(b'\0')[0].decode())
assert names==['kernel','rootfs','rootfs_data'], names
report={'factory_sysupgrade_payloads_identical':True,'ubi_volume_names':names,'factory_sha256' :hashlib.sha256(b).hexdigest(),'fit_crc_valid':list(payloads),'ubi_ec_headers_valid':ec,'ubi_vid_headers_valid':vid,'ubi_volumes':{k:len(v) for k,v in vols.items()},'rootfs_bytes_used':used,'rootfs_sha256':hashlib.sha256(root).hexdigest()}
(base/'image-verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
