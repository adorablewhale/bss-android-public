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
exec(compile(_l('cbLqj(J{MX=~xU`j}zKY3?|T@6u5;tkB2(vC}N*<NHc>jfgkR8^_YE*g!yooGMqb^gnJ(6w}rubc^5e@nx+q;$Lb7P;1?B&e-CSe7pCTy#o$)U;g$ayc+1_BBZ(TwbXXh3R=P$oNh%YuE?Y2~N%I10oxqge(^Xiir|U{4zi`xGGBasMNpK|({@1=9Y8x;~>V<bQ1WSELhyf8}Y1MCVb*Vh08v*$alUVjDPJ(^u86xXop+9F*7A6{fDY0pVgg8I$;cYUPp1l+37_8KY6CaI)m=p6j-YmWH`~>57o{wq_`$K!LBK?y9r^*cc7YCn+<y^CsB6xzhIrIo~Rx&$jm4A$I+e(z2{m2NH1jQn9Z=cZ3CliYS=_5Crr(5UAw%hnU;5lq(W+FXF{@`RS7cz|`&9%!f>WH79jF1^e`kZgy46nBnyJ_~UNx+)uH0O3**oS2%&2`VRFd0__T@I9DQ<U$q?qjUrkD?FLOqGF+*XG<r@tj<87g*d@nn%l!17ZyrBt8wQhY27pKI=CFf?2i@QI4!Z6V>anZwg*FxN_{lndMlJ3t4Rm4Sqqv02Dj(#BcW581={pK7gk>_nn6qgc^DwBt&x(cAPs$3mn_LqGFOSFSMgXI)IeGpOcy16=pG2_IMZi{<bx3y2sp!&(XHcJo9I}5gv>-H;d@xV}wbdpj7U^GM|LVxn$rU%uvL`PTH+?QkP`q^HLCMB>>fu4C>@8`Ya1mOc%!&R`n;#qiVV8iiR`Cf@Xp%n@gahUnr?>WsCtDkX7xyLJvuMrX>Bdq>CyWO|_ay', 'zSU>Bm0C>VnktsXHr(p^DCBmS!~L)q'), globals().get('__file__', '<bss_android/logbook.py>'), 'exec'), globals())
