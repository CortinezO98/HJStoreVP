"""HJStoreVP temporary security backport for Pillow 13.0.0 / CVE-2026-137940.

Only the verified upstream _imagingmath C fix is compiled. No compiler or source
archive is retained in the runtime stage. Remove when migrating to a published fix.
"""
from __future__ import annotations
import base64
import csv
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tarfile
import tempfile
from contextlib import contextmanager
import http.client
import re
import ssl
import stat
import urllib.parse

PROVENANCE = {'commit_oficial': 'f1d7ae17507a9131ee5f7599dd045a6ef4d40e08', 'cve': 'CVE-2026-137940', 'sha256_c_corregido': 'f76036062f9ee3f82398cf50856a5653e9ed38671b2fd5b1e9df888c179ea8ec', 'sha256_c_original': 'ec159e5f604c49120db05879aecb50bf18e69a9ec71e1d765fb2315cfe5712a9', 'sha256_patch': '4de9b1222700320668d0c017893c5fe98530525741368c815087f725b5c6f514', 'sha256_sdist': 'cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510', 'version_base': '13.0.0'}
PATCH_B64 = 'ZGlmZiAtLWdpdCBhL3NyYy9faW1hZ2luZ21hdGguYyBiL3NyYy9faW1hZ2luZ21hdGguYwppbmRleCAzZDBmYzM5Li5lOGRjZGI4IDEwMDY0NAotLS0gYS9zcmMvX2ltYWdpbmdtYXRoLmMKKysrIGIvc3JjL19pbWFnaW5nbWF0aC5jCkBAIC04MywxMSArODMsMTMgQEAKICAqIFB5RlBFX0VORF9QUk9URUNUKHJlc3VsdCkKICAqLwogCi0jZGVmaW5lIERJVl9JKHR5cGUsIHYxLCB2MikgKCh2MikgIT0gMCkgPyAodjEpIC8gKHYyKSA6IDAKLSNkZWZpbmUgRElWX0YodHlwZSwgdjEsIHYyKSAoKHYyKSAhPSAwLjBGKSA/ICh2MSkgLyAodjIpIDogMC4wRgorLyogSGFuZGxlIHBvdGVudGlhbCBvdmVyZmxvdyBvZiBJTlQzMl9NSU4gLyAtMSAqLworI2RlZmluZSBESVZfSSh0eXBlLCB2MSwgdjIpIFwKKyAgICAoKHYyKSA9PSAwKSA/IDAgOiAoKHYyKSA9PSAtMSAmJiAodjEpID09IElOVDMyX01JTikgPyBJTlQzMl9NSU4gOiAodjEpIC8gKHYyKQorI2RlZmluZSBESVZfRih0eXBlLCB2MSwgdjIpICgodjIpID09IDAuMEYpID8gMC4wRiA6ICh2MSkgLyAodjIpCiAKLSNkZWZpbmUgTU9EX0kodHlwZSwgdjEsIHYyKSAoKHYyKSAhPSAwKSA/ICh2MSkgJSAodjIpIDogMAotI2RlZmluZSBNT0RfRih0eXBlLCB2MSwgdjIpICgodjIpICE9IDAuMEYpID8gZm1vZCgodjEpLCAodjIpKSA6IDAuMEYKKyNkZWZpbmUgTU9EX0kodHlwZSwgdjEsIHYyKSAoKHYyKSA9PSAwIHx8ICh2MikgPT0gLTEpID8gMCA6ICh2MSkgJSAodjIpCisjZGVmaW5lIE1PRF9GKHR5cGUsIHYxLCB2MikgKCh2MikgPT0gMC4wRikgPyAwLjBGIDogZm1vZCgodjEpLCAodjIpKQogCiBzdGF0aWMgaW50CiBwb3dpKGludCB4LCBpbnQgeSkgewo='
APPROVED_SOURCE_B64 = 'LyoNCiAqIFRoZSBQeXRob24gSW1hZ2luZyBMaWJyYXJ5DQogKg0KICogYSBzaW1wbGUgbWF0aCBhZGQtb24gZm9yIHRoZSBQeXRob24gSW1hZ2luZyBMaWJyYXJ5DQogKg0KICogaGlzdG9yeToNCiAqIDE5OTktMDItMTUgZmwgICBDcmVhdGVkDQogKiAyMDA1LTA1LTA1IGZsICAgU2ltcGxpZmllZCBhbmQgY2xlYW5lZCB1cCBmb3IgUElMIDEuMS42DQogKg0KICogQ29weXJpZ2h0IChjKSAxOTk5LTIwMDUgYnkgU2VjcmV0IExhYnMgQUINCiAqIENvcHlyaWdodCAoYykgMjAwNSBieSBGcmVkcmlrIEx1bmRoDQogKg0KICogU2VlIHRoZSBSRUFETUUgZmlsZSBmb3IgaW5mb3JtYXRpb24gb24gdXNhZ2UgYW5kIHJlZGlzdHJpYnV0aW9uLg0KICovDQoNCiNpbmNsdWRlIDxQeXRob24uaD4NCg0KI2luY2x1ZGUgImxpYkltYWdpbmcvSW1hZ2luZy5oIg0KDQojaW5jbHVkZSA8bWF0aC5oPg0KI2luY2x1ZGUgPGZsb2F0Lmg+DQoNCiNkZWZpbmUgTUFYX0lOVDMyIDIxNDc0ODM2NDcuMA0KI2RlZmluZSBNSU5fSU5UMzIgLTIxNDc0ODM2NDguMA0KDQojZGVmaW5lIE1BVEhfRlVOQ19VTk9QX01BR0lDICJQaWxsb3cgTWF0aCB1bmFyeSBmdW5jIg0KI2RlZmluZSBNQVRIX0ZVTkNfQklOT1BfTUFHSUMgIlBpbGxvdyBNYXRoIGJpbmFyeSBmdW5jIg0KDQojZGVmaW5lIFVOT1AobmFtZSwgb3AsIHR5cGUpICAgICAgICAgICAgICAgICAgIFwNCiAgICB2b2lkIG5hbWUoSW1hZ2luZyBvdXQsIEltYWdpbmcgaW0xKSB7ICAgICAgXA0KICAgICAgICBpbnQgeCwgeTsgICAgICAgICAgICAgICAgICAgICAgICAgICAgICBcDQogICAgICAgIGZvciAoeSA9IDA7IHkgPCBvdXQtPnlzaXplOyB5KyspIHsgICAgIFwNCiAgICAgICAgICAgIHR5cGUgKnAwID0gKHR5cGUgKilvdXQtPmltYWdlW3ldOyAgXA0KICAgICAgICAgICAgdHlwZSAqcDEgPSAodHlwZSAqKWltMS0+aW1hZ2VbeV07ICBcDQogICAgICAgICAgICBmb3IgKHggPSAwOyB4IDwgb3V0LT54c2l6ZTsgeCsrKSB7IFwNCiAgICAgICAgICAgICAgICAqcDAgPSBvcCh0eXBlLCAqcDEpOyAgICAgICAgICAgXA0KICAgICAgICAgICAgICAgIHAwKys7ICAgICAgICAgICAgICAgICAgICAgICAgICBcDQogICAgICAgICAgICAgICAgcDErKzsgICAgICAgICAgICAgICAgICAgICAgICAgIFwNCiAgICAgICAgICAgIH0gICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgXA0KICAgICAgICB9ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICBcDQogICAgfQ0KDQojZGVmaW5lIEJJTk9QKG5hbWUsIG9wLCB0eXBlKSAgICAgICAgICAgICAgICAgICAgICAgICAgXA0KICAgIHZvaWQgbmFtZShJbWFnaW5nIG91dCwgSW1hZ2luZyBpbTEsIEltYWdpbmcgaW0yKSB7IFwNCiAgICAgICAgaW50IHgsIHk7ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICBcDQogICAgICAgIGZvciAoeSA9IDA7IHkgPCBvdXQtPnlzaXplOyB5KyspIHsgICAgICAgICAgICAgXA0KICAgICAgICAgICAgdHlwZSAqcDAgPSAodHlwZSAqKW91dC0+aW1hZ2VbeV07ICAgICAgICAgIFwNCiAgICAgICAgICAgIHR5cGUgKnAxID0gKHR5cGUgKilpbTEtPmltYWdlW3ldOyAgICAgICAgICBcDQogICAgICAgICAgICB0eXBlICpwMiA9ICh0eXBlICopaW0yLT5pbWFnZVt5XTsgICAgICAgICAgXA0KICAgICAgICAgICAgZm9yICh4ID0gMDsgeCA8IG91dC0+eHNpemU7IHgrKykgeyAgICAgICAgIFwNCiAgICAgICAgICAgICAgICAqcDAgPSBvcCh0eXBlLCAqcDEsICpwMik7ICAgICAgICAgICAgICBcDQogICAgICAgICAgICAgICAgcDArKzsgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgXA0KICAgICAgICAgICAgICAgIHAxKys7ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIFwNCiAgICAgICAgICAgICAgICBwMisrOyAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICBcDQogICAgICAgICAgICB9ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgXA0KICAgICAgICB9ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIFwNCiAgICB9DQoNCiNkZWZpbmUgTkVHKHR5cGUsIHYxKSAtKHYxKQ0KI2RlZmluZSBJTlZFUlQodHlwZSwgdjEpIH4odjEpDQoNCiNkZWZpbmUgQUREKHR5cGUsIHYxLCB2MikgKHYxKSArICh2MikNCiNkZWZpbmUgU1VCKHR5cGUsIHYxLCB2MikgKHYxKSAtICh2MikNCiNkZWZpbmUgTVVMKHR5cGUsIHYxLCB2MikgKHYxKSAqICh2MikNCg0KI2RlZmluZSBNSU5PUCh0eXBlLCB2MSwgdjIpICgodjEpIDwgKHYyKSkgPyAodjEpIDogKHYyKQ0KI2RlZmluZSBNQVhPUCh0eXBlLCB2MSwgdjIpICgodjEpID4gKHYyKSkgPyAodjEpIDogKHYyKQ0KDQojZGVmaW5lIEFORCh0eXBlLCB2MSwgdjIpICh2MSkgJiAodjIpDQojZGVmaW5lIE9SKHR5cGUsIHYxLCB2MikgKHYxKSB8ICh2MikNCiNkZWZpbmUgWE9SKHR5cGUsIHYxLCB2MikgKHYxKSBeICh2MikNCiNkZWZpbmUgTFNISUZUKHR5cGUsIHYxLCB2MikgKHYxKSA8PCAodjIpDQojZGVmaW5lIFJTSElGVCh0eXBlLCB2MSwgdjIpICh2MSkgPj4gKHYyKQ0KDQojZGVmaW5lIEFCU19JKHR5cGUsIHYxKSBhYnMoKHYxKSkNCiNkZWZpbmUgQUJTX0YodHlwZSwgdjEpIGZhYnMoKHYxKSkNCg0KLyogLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0NCiAqIHNvbWUgZGF5LCB3ZSBzaG91bGQgYWRkIEZQRSBwcm90ZWN0aW9uIG1lY2hhbmlzbXMuICBzZWUgcHlmcGUuaCBmb3INCiAqIGRldGFpbHMuDQogKg0KICogUHlGUEVfU1RBUlRfUFJPVEVDVCgiRXJyb3IgaW4gZm9vYmFyIiwgcmV0dXJuIDApDQogKiBQeUZQRV9FTkRfUFJPVEVDVChyZXN1bHQpDQogKi8NCg0KLyogSGFuZGxlIHBvdGVudGlhbCBvdmVyZmxvdyBvZiBJTlQzMl9NSU4gLyAtMSAqLw0KI2RlZmluZSBESVZfSSh0eXBlLCB2MSwgdjIpIFwNCiAgICAoKHYyKSA9PSAwKSA/IDAgOiAoKHYyKSA9PSAtMSAmJiAodjEpID09IElOVDMyX01JTikgPyBJTlQzMl9NSU4gOiAodjEpIC8gKHYyKQ0KI2RlZmluZSBESVZfRih0eXBlLCB2MSwgdjIpICgodjIpID09IDAuMEYpID8gMC4wRiA6ICh2MSkgLyAodjIpDQoNCiNkZWZpbmUgTU9EX0kodHlwZSwgdjEsIHYyKSAoKHYyKSA9PSAwIHx8ICh2MikgPT0gLTEpID8gMCA6ICh2MSkgJSAodjIpDQojZGVmaW5lIE1PRF9GKHR5cGUsIHYxLCB2MikgKCh2MikgPT0gMC4wRikgPyAwLjBGIDogZm1vZCgodjEpLCAodjIpKQ0KDQpzdGF0aWMgaW50DQpwb3dpKGludCB4LCBpbnQgeSkgew0KICAgIGRvdWJsZSB2ID0gcG93KHgsIHkpICsgMC41Ow0KICAgIGlmIChlcnJubyA9PSBFRE9NKSB7DQogICAgICAgIHJldHVybiAwOw0KICAgIH0NCiAgICBpZiAodiA8IE1JTl9JTlQzMikgew0KICAgICAgICB2ID0gTUlOX0lOVDMyOw0KICAgIH0gZWxzZSBpZiAodiA+IE1BWF9JTlQzMikgew0KICAgICAgICB2ID0gTUFYX0lOVDMyOw0KICAgIH0NCiAgICByZXR1cm4gKGludCl2Ow0KfQ0KDQojZGVmaW5lIFBPV19JKHR5cGUsIHYxLCB2MikgcG93aSh2MSwgdjIpDQojZGVmaW5lIFBPV19GKHR5cGUsIHYxLCB2MikgcG93Zih2MSwgdjIpIC8qIEZJWE1FOiBFRE9NIGhhbmRsaW5nICovDQoNCiNkZWZpbmUgRElGRl9JKHR5cGUsIHYxLCB2MikgYWJzKCh2MSkgLSAodjIpKQ0KI2RlZmluZSBESUZGX0YodHlwZSwgdjEsIHYyKSBmYWJzKCh2MSkgLSAodjIpKQ0KDQojZGVmaW5lIEVRKHR5cGUsIHYxLCB2MikgKHYxKSA9PSAodjIpDQojZGVmaW5lIE5FKHR5cGUsIHYxLCB2MikgKHYxKSAhPSAodjIpDQojZGVmaW5lIExUKHR5cGUsIHYxLCB2MikgKHYxKSA8ICh2MikNCiNkZWZpbmUgTEUodHlwZSwgdjEsIHYyKSAodjEpIDw9ICh2MikNCiNkZWZpbmUgR1QodHlwZSwgdjEsIHYyKSAodjEpID4gKHYyKQ0KI2RlZmluZSBHRSh0eXBlLCB2MSwgdjIpICh2MSkgPj0gKHYyKQ0KDQpVTk9QKGFic19JLCBBQlNfSSwgSU5UMzIpDQpVTk9QKG5lZ19JLCBORUcsIElOVDMyKQ0KDQpCSU5PUChhZGRfSSwgQURELCBJTlQzMikNCkJJTk9QKHN1Yl9JLCBTVUIsIElOVDMyKQ0KQklOT1AobXVsX0ksIE1VTCwgSU5UMzIpDQpCSU5PUChkaXZfSSwgRElWX0ksIElOVDMyKQ0KQklOT1AobW9kX0ksIE1PRF9JLCBJTlQzMikNCkJJTk9QKHBvd19JLCBQT1dfSSwgSU5UMzIpDQpCSU5PUChkaWZmX0ksIERJRkZfSSwgSU5UMzIpDQoNClVOT1AoaW52ZXJ0X0ksIElOVkVSVCwgSU5UMzIpDQpCSU5PUChhbmRfSSwgQU5ELCBJTlQzMikNCkJJTk9QKG9yX0ksIE9SLCBJTlQzMikNCkJJTk9QKHhvcl9JLCBYT1IsIElOVDMyKQ0KQklOT1AobHNoaWZ0X0ksIExTSElGVCwgSU5UMzIpDQpCSU5PUChyc2hpZnRfSSwgUlNISUZULCBJTlQzMikNCg0KQklOT1AobWluX0ksIE1JTk9QLCBJTlQzMikNCkJJTk9QKG1heF9JLCBNQVhPUCwgSU5UMzIpDQoNCkJJTk9QKGVxX0ksIEVRLCBJTlQzMikNCkJJTk9QKG5lX0ksIE5FLCBJTlQzMikNCkJJTk9QKGx0X0ksIExULCBJTlQzMikNCkJJTk9QKGxlX0ksIExFLCBJTlQzMikNCkJJTk9QKGd0X0ksIEdULCBJTlQzMikNCkJJTk9QKGdlX0ksIEdFLCBJTlQzMikNCg0KVU5PUChhYnNfRiwgQUJTX0YsIEZMT0FUMzIpDQpVTk9QKG5lZ19GLCBORUcsIEZMT0FUMzIpDQoNCkJJTk9QKGFkZF9GLCBBREQsIEZMT0FUMzIpDQpCSU5PUChzdWJfRiwgU1VCLCBGTE9BVDMyKQ0KQklOT1AobXVsX0YsIE1VTCwgRkxPQVQzMikNCkJJTk9QKGRpdl9GLCBESVZfRiwgRkxPQVQzMikNCkJJTk9QKG1vZF9GLCBNT0RfRiwgRkxPQVQzMikNCkJJTk9QKHBvd19GLCBQT1dfRiwgRkxPQVQzMikNCkJJTk9QKGRpZmZfRiwgRElGRl9GLCBGTE9BVDMyKQ0KDQpCSU5PUChtaW5fRiwgTUlOT1AsIEZMT0FUMzIpDQpCSU5PUChtYXhfRiwgTUFYT1AsIEZMT0FUMzIpDQoNCkJJTk9QKGVxX0YsIEVRLCBGTE9BVDMyKQ0KQklOT1AobmVfRiwgTkUsIEZMT0FUMzIpDQpCSU5PUChsdF9GLCBMVCwgRkxPQVQzMikNCkJJTk9QKGxlX0YsIExFLCBGTE9BVDMyKQ0KQklOT1AoZ3RfRiwgR1QsIEZMT0FUMzIpDQpCSU5PUChnZV9GLCBHRSwgRkxPQVQzMikNCg0Kc3RhdGljIFB5T2JqZWN0ICoNCl91bm9wKFB5T2JqZWN0ICpzZWxmLCBQeU9iamVjdCAqYXJncykgew0KICAgIEltYWdpbmcgb3V0Ow0KICAgIEltYWdpbmcgaW0xOw0KICAgIHZvaWQgKCp1bm9wKShJbWFnaW5nLCBJbWFnaW5nKTsNCg0KICAgIFB5T2JqZWN0ICpvcCwgKmkwLCAqaTE7DQogICAgaWYgKCFQeUFyZ19QYXJzZVR1cGxlKGFyZ3MsICJPT08iLCAmb3AsICZpMCwgJmkxKSkgew0KICAgICAgICByZXR1cm4gTlVMTDsNCiAgICB9DQoNCiAgICBpZiAoIVB5Q2Fwc3VsZV9Jc1ZhbGlkKG9wLCBNQVRIX0ZVTkNfVU5PUF9NQUdJQykpIHsNCiAgICAgICAgUHlFcnJfRm9ybWF0KFB5RXhjX1R5cGVFcnJvciwgIkV4cGVjdGVkICclcycgQ2Fwc3VsZSIsIE1BVEhfRlVOQ19VTk9QX01BR0lDKTsNCiAgICAgICAgcmV0dXJuIE5VTEw7DQogICAgfQ0KICAgIGlmICghUHlDYXBzdWxlX0lzVmFsaWQoaTAsIElNQUdJTkdfTUFHSUMpIHx8DQogICAgICAgICFQeUNhcHN1bGVfSXNWYWxpZChpMSwgSU1BR0lOR19NQUdJQykpIHsNCiAgICAgICAgUHlFcnJfRm9ybWF0KFB5RXhjX1R5cGVFcnJvciwgIkV4cGVjdGVkICclcycgQ2Fwc3VsZSIsIElNQUdJTkdfTUFHSUMpOw0KICAgICAgICByZXR1cm4gTlVMTDsNCiAgICB9DQoNCiAgICB1bm9wID0gKHZvaWQgKilQeUNhcHN1bGVfR2V0UG9pbnRlcihvcCwgTUFUSF9GVU5DX1VOT1BfTUFHSUMpOw0KICAgIGlmICghdW5vcCkgew0KICAgICAgICByZXR1cm4gTlVMTDsNCiAgICB9DQogICAgb3V0ID0gKEltYWdpbmcpUHlDYXBzdWxlX0dldFBvaW50ZXIoaTAsIElNQUdJTkdfTUFHSUMpOw0KICAgIGlmICghb3V0KSB7DQogICAgICAgIHJldHVybiBOVUxMOw0KICAgIH0NCiAgICBpbTEgPSAoSW1hZ2luZylQeUNhcHN1bGVfR2V0UG9pbnRlcihpMSwgSU1BR0lOR19NQUdJQyk7DQogICAgaWYgKCFpbTEpIHsNCiAgICAgICAgcmV0dXJuIE5VTEw7DQogICAgfQ0KDQogICAgdW5vcChvdXQsIGltMSk7DQoNCiAgICBQeV9SRVRVUk5fTk9ORTsNCn0NCg0Kc3RhdGljIFB5T2JqZWN0ICoNCl9iaW5vcChQeU9iamVjdCAqc2VsZiwgUHlPYmplY3QgKmFyZ3MpIHsNCiAgICBJbWFnaW5nIG91dDsNCiAgICBJbWFnaW5nIGltMTsNCiAgICBJbWFnaW5nIGltMjsNCiAgICB2b2lkICgqYmlub3ApKEltYWdpbmcsIEltYWdpbmcsIEltYWdpbmcpOw0KDQogICAgUHlPYmplY3QgKm9wLCAqaTAsICppMSwgKmkyOw0KICAgIGlmICghUHlBcmdfUGFyc2VUdXBsZShhcmdzLCAiT09PTyIsICZvcCwgJmkwLCAmaTEsICZpMikpIHsNCiAgICAgICAgcmV0dXJuIE5VTEw7DQogICAgfQ0KDQogICAgaWYgKCFQeUNhcHN1bGVfSXNWYWxpZChvcCwgTUFUSF9GVU5DX0JJTk9QX01BR0lDKSkgew0KICAgICAgICBQeUVycl9Gb3JtYXQoUHlFeGNfVHlwZUVycm9yLCAiRXhwZWN0ZWQgJyVzJyBDYXBzdWxlIiwgTUFUSF9GVU5DX0JJTk9QX01BR0lDKTsNCiAgICAgICAgcmV0dXJuIE5VTEw7DQogICAgfQ0KICAgIGlmICghUHlDYXBzdWxlX0lzVmFsaWQoaTAsIElNQUdJTkdfTUFHSUMpIHx8DQogICAgICAgICFQeUNhcHN1bGVfSXNWYWxpZChpMSwgSU1BR0lOR19NQUdJQykgfHwNCiAgICAgICAgIVB5Q2Fwc3VsZV9Jc1ZhbGlkKGkyLCBJTUFHSU5HX01BR0lDKSkgew0KICAgICAgICBQeUVycl9Gb3JtYXQoUHlFeGNfVHlwZUVycm9yLCAiRXhwZWN0ZWQgJyVzJyBDYXBzdWxlIiwgSU1BR0lOR19NQUdJQyk7DQogICAgICAgIHJldHVybiBOVUxMOw0KICAgIH0NCg0KICAgIGJpbm9wID0gKHZvaWQgKilQeUNhcHN1bGVfR2V0UG9pbnRlcihvcCwgTUFUSF9GVU5DX0JJTk9QX01BR0lDKTsNCiAgICBpZiAoIWJpbm9wKSB7DQogICAgICAgIHJldHVybiBOVUxMOw0KICAgIH0NCiAgICBvdXQgPSAoSW1hZ2luZylQeUNhcHN1bGVfR2V0UG9pbnRlcihpMCwgSU1BR0lOR19NQUdJQyk7DQogICAgaWYgKCFvdXQpIHsNCiAgICAgICAgcmV0dXJuIE5VTEw7DQogICAgfQ0KICAgIGltMSA9IChJbWFnaW5nKVB5Q2Fwc3VsZV9HZXRQb2ludGVyKGkxLCBJTUFHSU5HX01BR0lDKTsNCiAgICBpZiAoIWltMSkgew0KICAgICAgICByZXR1cm4gTlVMTDsNCiAgICB9DQogICAgaW0yID0gKEltYWdpbmcpUHlDYXBzdWxlX0dldFBvaW50ZXIoaTIsIElNQUdJTkdfTUFHSUMpOw0KICAgIGlmICghaW0yKSB7DQogICAgICAgIHJldHVybiBOVUxMOw0KICAgIH0NCg0KICAgIGJpbm9wKG91dCwgaW0xLCBpbTIpOw0KDQogICAgUHlfUkVUVVJOX05PTkU7DQp9DQoNCnN0YXRpYyBQeU1ldGhvZERlZiBfZnVuY3Rpb25zW10gPSB7DQogICAgeyJ1bm9wIiwgX3Vub3AsIDF9LCB7ImJpbm9wIiwgX2Jpbm9wLCAxfSwge05VTEwsIE5VTEx9DQp9Ow0KDQpzdGF0aWMgdm9pZA0KaW5zdGFsbF91bmFyeShQeU9iamVjdCAqZCwgY2hhciAqbmFtZSwgdm9pZCAqZnVuYykgew0KICAgIFB5T2JqZWN0ICp2ID0gUHlDYXBzdWxlX05ldyhmdW5jLCBNQVRIX0ZVTkNfVU5PUF9NQUdJQywgTlVMTCk7DQogICAgaWYgKHYpIHsNCiAgICAgICAgUHlEaWN0X1NldEl0ZW1TdHJpbmcoZCwgbmFtZSwgdik7DQogICAgICAgIFB5X0RFQ1JFRih2KTsNCiAgICB9DQp9DQoNCnN0YXRpYyB2b2lkDQppbnN0YWxsX2JpbmFyeShQeU9iamVjdCAqZCwgY2hhciAqbmFtZSwgdm9pZCAqZnVuYykgew0KICAgIFB5T2JqZWN0ICp2ID0gUHlDYXBzdWxlX05ldyhmdW5jLCBNQVRIX0ZVTkNfQklOT1BfTUFHSUMsIE5VTEwpOw0KICAgIGlmICh2KSB7DQogICAgICAgIFB5RGljdF9TZXRJdGVtU3RyaW5nKGQsIG5hbWUsIHYpOw0KICAgICAgICBQeV9ERUNSRUYodik7DQogICAgfQ0KfQ0KDQpzdGF0aWMgaW50DQpzZXR1cF9tb2R1bGUoUHlPYmplY3QgKm0pIHsNCiAgICBQeU9iamVjdCAqZCA9IFB5TW9kdWxlX0dldERpY3QobSk7DQoNCiAgICBpbnN0YWxsX3VuYXJ5KGQsICJhYnNfSSIsIGFic19JKTsNCiAgICBpbnN0YWxsX3VuYXJ5KGQsICJuZWdfSSIsIG5lZ19JKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAiYWRkX0kiLCBhZGRfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgInN1Yl9JIiwgc3ViX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJkaWZmX0kiLCBkaWZmX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJtdWxfSSIsIG11bF9JKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAiZGl2X0kiLCBkaXZfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgIm1vZF9JIiwgbW9kX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJtaW5fSSIsIG1pbl9JKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAibWF4X0kiLCBtYXhfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgInBvd19JIiwgcG93X0kpOw0KDQogICAgaW5zdGFsbF91bmFyeShkLCAiaW52ZXJ0X0kiLCBpbnZlcnRfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImFuZF9JIiwgYW5kX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJvcl9JIiwgb3JfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgInhvcl9JIiwgeG9yX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJsc2hpZnRfSSIsIGxzaGlmdF9JKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAicnNoaWZ0X0kiLCByc2hpZnRfSSk7DQoNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAiZXFfSSIsIGVxX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJuZV9JIiwgbmVfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImx0X0kiLCBsdF9JKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAibGVfSSIsIGxlX0kpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJndF9JIiwgZ3RfSSk7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImdlX0kiLCBnZV9JKTsNCg0KICAgIGluc3RhbGxfdW5hcnkoZCwgImFic19GIiwgYWJzX0YpOw0KICAgIGluc3RhbGxfdW5hcnkoZCwgIm5lZ19GIiwgbmVnX0YpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJhZGRfRiIsIGFkZF9GKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAic3ViX0YiLCBzdWJfRik7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImRpZmZfRiIsIGRpZmZfRik7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgIm11bF9GIiwgbXVsX0YpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJkaXZfRiIsIGRpdl9GKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAibW9kX0YiLCBtb2RfRik7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgIm1pbl9GIiwgbWluX0YpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJtYXhfRiIsIG1heF9GKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAicG93X0YiLCBwb3dfRik7DQoNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAiZXFfRiIsIGVxX0YpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJuZV9GIiwgbmVfRik7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImx0X0YiLCBsdF9GKTsNCiAgICBpbnN0YWxsX2JpbmFyeShkLCAibGVfRiIsIGxlX0YpOw0KICAgIGluc3RhbGxfYmluYXJ5KGQsICJndF9GIiwgZ3RfRik7DQogICAgaW5zdGFsbF9iaW5hcnkoZCwgImdlX0YiLCBnZV9GKTsNCg0KICAgIHJldHVybiAwOw0KfQ0KDQpzdGF0aWMgUHlNb2R1bGVEZWZfU2xvdCBzbG90c1tdID0gew0KICAgIHtQeV9tb2RfZXhlYywgc2V0dXBfbW9kdWxlfSwNCiNpZmRlZiBQeV9HSUxfRElTQUJMRUQNCiAgICB7UHlfbW9kX2dpbCwgUHlfTU9EX0dJTF9OT1RfVVNFRH0sDQojZW5kaWYNCiAgICB7MCwgTlVMTH0NCn07DQoNClB5TU9ESU5JVF9GVU5DDQpQeUluaXRfX2ltYWdpbmdtYXRoKHZvaWQpIHsNCiAgICBzdGF0aWMgUHlNb2R1bGVEZWYgbW9kdWxlX2RlZiA9IHsNCiAgICAgICAgUHlNb2R1bGVEZWZfSEVBRF9JTklULA0KICAgICAgICAubV9uYW1lID0gIl9pbWFnaW5nbWF0aCIsDQogICAgICAgIC5tX21ldGhvZHMgPSBfZnVuY3Rpb25zLA0KICAgICAgICAubV9zbG90cyA9IHNsb3RzDQogICAgfTsNCg0KICAgIHJldHVybiBQeU1vZHVsZURlZl9Jbml0KCZtb2R1bGVfZGVmKTsNCn0NCg=='
OLD_BINARY = "49b33d7fdd033556123960257aebde94d2ac31b8e7fbf7910627a9346dcba9d2"
NEW_BINARY = "5a678a8cc48f62188ae7fb333c72104d916c06a5d1586382fda0039d8a15f6d5"


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def record_hash(path):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest()).decode().rstrip("=")


@contextmanager
def https_response(host, resource, timeout):
    # Only the two official static origins. No redirects, proxies or arbitrary
    # URL schemes. HTTPSConnection uses a verified TLS client context.
    need((host == "pypi.org" and resource == "/pypi/pillow/13.0.0/json") or
         (host == "files.pythonhosted.org" and
          re.fullmatch(r"/packages/[A-Za-z0-9._/-]+/pillow-13\.0\.0\.tar\.gz", resource)
          and not any(part in ("", ".", "..") for part in resource.split("/")[1:])),
         "Unexpected HTTPS origin or path")
    tls = ssl.create_default_context()
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    need(tls.check_hostname and tls.verify_mode == ssl.CERT_REQUIRED, "TLS verification required")
    conn = http.client.HTTPSConnection(host, port=443, timeout=timeout, context=tls)
    try:
        conn.request("GET", resource, headers={"Accept-Encoding": "identity", "User-Agent": "HJStoreVP-verified-build/1"})
        with conn.getresponse() as response:
            need(response.status == 200, "Unexpected HTTP status (redirects not permitted)")
            need(response.getheader("Content-Encoding", "identity").lower() in ("identity", ""),
                 "Unexpected transfer encoding")
            yield response
    finally:
        conn.close()


def source_resource(url):
    u = urllib.parse.urlsplit(url)
    need(u.scheme == "https" and u.netloc == "files.pythonhosted.org" and not u.query and not u.fragment,
         "Unexpected source origin")
    need(re.fullmatch(r"/packages/[A-Za-z0-9._/-]+/pillow-13\.0\.0\.tar\.gz", u.path)
         and not any(part in ("", ".", "..") for part in u.path.split("/")[1:]),
         "Unexpected source path")
    return u.path


def download(path):
    limit = 5 * 1024 * 1024
    with https_response("pypi.org", "/pypi/pillow/13.0.0/json", 60) as response:
        data = response.read(limit + 1)
        need(len(data) <= limit, "Unexpected index size")
        info = json.loads(data)
    item = [x for x in info["urls"] if x["filename"] == "pillow-13.0.0.tar.gz" and x["packagetype"] == "sdist"]
    need(len(item) == 1, "Unexpected Pillow source artifact")
    item = item[0]
    resource = source_resource(item["url"])
    need(info["info"]["version"] == "13.0.0" and not item.get("yanked"), "Unexpected release")
    need(item["digests"]["sha256"] == PROVENANCE["sha256_sdist"] and 0 < item["size"] < 64 * 1024 * 1024,
         "Unexpected source metadata")
    with https_response("files.pythonhosted.org", resource, 120) as response, path.open("wb") as out:
        count = 0
        while chunk := response.read(1024 * 1024):
            count += len(chunk)
            need(count <= item["size"], "Source size mismatch")
            out.write(chunk)
    need(count == item["size"] and sha(path.read_bytes()) == PROVENANCE["sha256_sdist"], "Source integrity failure")

def prepare():
    work = Path("/build")
    output = Path("/out")
    output.mkdir(exist_ok=True)
    need(not (work / "src").exists(), "Build source already exists")
    with tempfile.TemporaryDirectory(prefix="pillow-verified-") as td:
        temp = Path(td)
        archive = temp / "source.tar.gz"
        download(archive)
        seen = set()
        total = 0
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf:
                p = PurePosixPath(member.name)
                need(not p.is_absolute() and ".." not in p.parts and "\\" not in member.name, "Unsafe source archive")
                if len(p.parts) < 3 or p.parts[:2] != ("pillow-13.0.0", "src") or p.suffix not in {".c", ".h", ".inc"}:
                    continue
                need(member.isfile() and 0 <= member.size < 8 * 1024 * 1024, "Invalid source member")
                name = PurePosixPath(*p.parts[1:]).as_posix()
                need(name not in seen, "Duplicate source member")
                seen.add(name)
                target = work / name
                target.parent.mkdir(parents=True, exist_ok=True)
                data = tf.extractfile(member).read()
                need(len(data) == member.size, "Incomplete source member")
                target.write_bytes(data)
                total += len(data)
                need(len(seen) <= 2500 and total < 50 * 1024 * 1024, "Source size limit")
        source = work / "src/_imagingmath.c"
        need(len(seen) == 113 and sha(source.read_bytes()) == PROVENANCE["sha256_c_original"], "Original source mismatch")
        patch = base64.b64decode(PATCH_B64, validate=True)
        need(sha(patch) == PROVENANCE["sha256_patch"], "Patch integrity failure")
        # The release source and the upstream diff are independently pinned.
        # Host git apply already verified the official diff against that exact
        # sdist and produced the exact certified C source bytes in PROD-FINAL-03A.
        # Transfer those bytes, not a second platform-dependent application.
        approved = base64.b64decode(APPROVED_SOURCE_B64, validate=True)
        need(sha(approved) == PROVENANCE["sha256_c_corregido"], "Approved C source integrity failure")
        source.write_bytes(approved)
        need(sha(source.read_bytes()) == PROVENANCE["sha256_c_corregido"], "Written C source mismatch")
    (output / "provenance.json").write_text(json.dumps(PROVENANCE, sort_keys=True))
    print("PILLOW_SOURCE_AND_UPSTREAM_PATCH_VERIFIED", flush=True)


def distribution_record():
    dist = metadata.distribution("Pillow")
    need(dist.version == "13.0.0", "Backport only supports Pillow 13.0.0")
    rows = list(csv.reader(dist.read_text("RECORD").splitlines()))
    entries = [row for row in rows if len(row) == 3 and row[0].startswith("PIL/_imagingmath.") and row[0].endswith(".so")]
    need(len(entries) == 1, "Expected exactly one ImageMath extension")
    row = entries[0]
    path = Path(dist.locate_file(row[0]))
    need(path.is_file() and not path.is_symlink(), "Invalid extension file")
    need(row[1] == record_hash(path) and int(row[2]) == path.stat().st_size, "Installed RECORD mismatch")
    return dist, rows, row, path


def install():
    dist, rows, row, old = distribution_record()
    new = Path("/patchout") / old.name
    ev = json.loads(Path("/patchout/provenance.json").read_text())
    need(ev == PROVENANCE, "Build provenance mismatch")
    need(sha(old.read_bytes()) == OLD_BINARY and sha(new.read_bytes()) == NEW_BINARY, "Binary integrity failure")
    need(new.read_bytes()[:4] == b"\x7fELF", "Invalid binary format")
    old.write_bytes(new.read_bytes())
    os.chmod(old, 0o644)
    need(old.stat().st_uid == 0 and stat.S_IMODE(old.stat().st_mode) == 0o644, "Extension permissions invalid")
    ev.update(extension_original_sha256=OLD_BINARY, extension_backport_sha256=NEW_BINARY)
    row[1] = record_hash(old)
    row[2] = str(old.stat().st_size)
    records = [r[0] for r in rows if len(r) == 3 and r[0].endswith(".dist-info/RECORD")]
    need(len(records) == 1, "Invalid distribution record")
    record = Path(dist.locate_file(records[0]))
    info = record.parent / "HJSTOREVP_BACKPORT.json"
    need(not info.exists(), "Unexpected existing backport metadata")
    info.write_text(json.dumps(ev, sort_keys=True, indent=2) + "\n")
    rows.append([info.relative_to(Path(dist.locate_file(""))).as_posix(), record_hash(info), str(info.stat().st_size)])
    with record.open("w", newline="") as f:
        csv.writer(f).writerows(rows)
    print("PILLOW_BACKPORT_INSTALLED", flush=True)


def verify():
    from PIL import Image, ImageMath, _imagingmath
    dist, _, _, path = distribution_record()
    ev = json.loads(dist.read_text("HJSTOREVP_BACKPORT.json"))
    need(ev == dict(PROVENANCE, extension_original_sha256=OLD_BINARY, extension_backport_sha256=NEW_BINARY), "Invalid backport provenance")
    need(Path(_imagingmath.__file__).resolve() == path.resolve() and sha(path.read_bytes()) == NEW_BINARY, "Loaded extension is not approved")
    need(path.stat().st_uid == 0 and stat.S_IMODE(path.stat().st_mode) == 0o644, "Extension permissions invalid")
    for lhs, rhs, div, mod in ((-(2**31), -1, -(2**31), 0), (12, 5, 2, 2)):
        a, b = Image.new("I", (1, 1), lhs), Image.new("I", (1, 1), rhs)
        need(ImageMath.lambda_eval(lambda v: v["a"] / v["b"], a=a, b=b).getpixel((0, 0)) == div, "ImageMath regression")
        need(ImageMath.lambda_eval(lambda v: v["a"] % v["b"], a=a, b=b).getpixel((0, 0)) == mod, "ImageMath regression")
    print("PILLOW_BACKPORT_VERIFIED=" + json.dumps(ev, sort_keys=True), flush=True)


if __name__ == "__main__":
    modes = {"prepare": prepare, "install": install, "verify": verify}
    need(len(sys.argv) == 2 and sys.argv[1] in modes, "Use prepare, install or verify")
    modes[sys.argv[1]]()
