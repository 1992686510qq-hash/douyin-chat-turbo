import asyncio as _A, concurrent.futures as _cf, contextlib as _cl, hashlib, io, os, pathlib, socket, sys, time, urllib.parse as _up, urllib.request as _ur, aiohttp, orjson as _J, extractor.models as _M
from google.protobuf import descriptor_pb2 as _dpb, descriptor_pool as _dpl, message_factory as _mf
from google.protobuf.internal.encoder import _VarintBytes as _vb
_D0, _D1, _P, _S, _TO, _T = "https://www.douyin.com", "https://imapi.douyin.com", pathlib.Path, _cl.suppress(Exception), aiohttp.ClientTimeout, type
CHAT_URL, _FL, _G, _K, _SL = f"{_D0}/chat?isPopup=1", 1672502400000000, _A.gather, _A.create_task, _A.sleep
USER_DATA_DIR, _MD, _CF = str(_B := _P(__file__).resolve().parents[1] / "data/browser_profile"), _B.parent / "media", _B / ".api_session_cache.json"
_HD = {"Referer": CHAT_URL, "Origin": _D0, "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0.0.0 Safari/537.36"}
_PH, _DU, _FM, _AE = dict.fromkeys(("Content-Type", "Accept"), "application/x-protobuf"), {"wait_until": "domcontentloaded"}, " FROM messages WHERE ", "认证已失效 (401/403)，请重新登录"
_SM = "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET ref_msg=IFNULL(NULLIF(ref_msg,''),excluded.ref_msg)"
_SU, _SQ = (_U0 := "UPDATE messages SET seq=") + "? WHERE msg_id=?", f"WITH r AS (SELECT msg_id i,ROW_NUMBER() OVER (ORDER BY seq) n{_FM}conv_id=?) {_U0}n FROM r WHERE msg_id=i"
with _S: [s.reconfigure(errors="replace") for s in (sys.stdout, sys.stderr)]
_PS = ("R:si1,hb2 M:cb1,si3,fi4,ui7,jb8,ri11,vi12,ki17,qR18 P:m*M1,ni2,hi3 U:ui1,sb5 K:i*U1 C:nb5,ib7 S:fi5 I:cb1,si2,ti3,pK6,oC50,zS51 V:iI1,m*M2 "
    "L:c*V1,hi2,ni3,ai4,bi6,di7 G:si1,m*M3,cb4,p*U5,ti6 H:c*G4 J:m*M2,cb5 N:ni1,c*J2,hi3 O:ni3 Q:uN1,cO2,fO4 B:pP301,pH1000,pL2043,pQ2048 E:ci3,bB6,ui13")
_Env = _mf.GetMessageClass(_dpl.DescriptorPool().AddSerializedFile(_dpb.FileDescriptorProto(name="m", message_type=[{"name": nm, "field": [{"number": int((k := x[1:].lstrip("*"))[1:]),
    "name": x[0] + k[1:] if nm == "B" else x[0], "label": 3 if x[1] == "*" else 1, "type": {"i": 3, "b": 12}.get(k[0], 11), **({} if k[0] in "ib" else {"type_name": k[0]})}
    for x in fs.split(",")]} for nm, fs in (b.split(":") for b in _PS.split())]).SerializeToString()).message_types_by_name["E"])
_hl, _b2s, _jd, _md5 = lambda: os.getenv("HEADLESS", "").lower() == "true", lambda b: b.decode("utf-8", "replace"), lambda x: _J.dumps(x).decode(), lambda s: hashlib.md5(s.encode()).hexdigest()
_pf = lambda n, v: _vb(n << 3) + _vb(v) if _T(v) is int else _vb(n << 3 | 2) + _vb(len(b := v.encode() if _T(v) is str else v)) + b
_pfs, _wb = lambda ps: b"".join(_pf(k, v) for k, v in ps.items()), lambda p, d: p.parent.mkdir(parents=True, exist_ok=True) or p.write_bytes(d)
_u1, _fetch = lambda o, k="url_list": ul[0] if _T(o) is dict and (ul := o.get(k)) and _T(ul[0]) is str else None, lambda u, t=20: _ur.urlopen(_ur.Request(u, headers=_HD), timeout=t).read()
_reseq = lambda db, cid: db.executemany(_SU, [(i, r[0]) for i, r in enumerate(db.execute(f"SELECT msg_id{_FM}conv_id=? ORDER BY seq", (cid,)), 1)])
def _save_emoji(url, emoji_dir):
    dst = _P(emoji_dir) / (fn := f"{_md5(p := _up.urlparse(url).path)[:16]}{e if (e := _P(p).suffix.lower()) in '.jpg .jpeg .png .webp .gif'.split() else '.png'}")
    return None if not dst.exists() and (len(d := _fetch(url)) < 100 or not _wb(dst, d)) else f"emoji/{fn}"
def _save_image(origin_url, skey_hex, server_id, img_dir, video_dir=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    vd = video_dir or _P(img_dir).parent / "videos"
    hit = next((f"{p}/{fn}" for d, p in ((img_dir, "images"), (vd, "videos")) for e in ".jpg .png .webp .gif .mp4".split() if (_P(d) / (fn := f"{server_id}{e}")).exists()), None)
    if hit or len(raw := _fetch(origin_url)) < 28: return hit
    b = AESGCM(bytes.fromhex(skey_hex)).decrypt(raw[:12], raw[12:], None)
    b4, b8, heif = b[:4], b[8:12], (ft := b[4:8] == b"ftyp") and b[8:12] in b"heic heix mif1 msf1 hevc hevx heim heis hevm hevs".split()
    ext = ".png" if b4 == b"\x89PNG" else ".webp" if b4 == b"RIFF" and b8 == b"WEBP" else ".gif" if b[:3] == b"GIF" else ".mp4" if ft and not heif else ".jpg"
    if heif:
        import pillow_heif
        b = pillow_heif.open_heif(b).to_pillow().convert("RGB").save(buf := io.BytesIO(), "JPEG", quality=90) or buf.getvalue()
    return _wb(_P(vd if (v := ext == ".mp4") else img_dir) / (fn := f"{server_id}{ext}"), b) and f"{'videos' if v else 'images'}/{fn}"
def _classify(m, users, my_uid):
    s, a, mt, ms, t, im, vu, md, rf, N = _b2s(m.j), -1, 1, str(m.s), None, None, None, None, None, None
    with _S:
        if _T(cj := _J.loads(m.j)) is dict:
            g = lambda k, d="": cj.get(k) or d
            a, t, pd, dn = cj.get("aweType", -1), g("text") or g("description"), g("push_detail"), g("display_name")
            mt, t, im, vu, md = (*((2, t or dn or "[表情]", u := _u1(g("url")), N, u and ("emoji", u, N)) if a in {500,501,507,508,510,514,516} else
                (3, t or "[图片]", next((u for k in "large medium origin thumb".split() if (u := _u1(r, f"{k}_url_list"))), N), N, r.get("skey") and (o := _u1(r, "origin_url_list")) and ("image", o,
                r["skey"])) if a in {2702,2703,2704} and _T(r := g("resource_url", {})) is dict else (4, (g("comment") or t or pd or g("aweme_title") if a in {10401,10500,11029} else t or a > 11050
                and pd) or "[分享]", _u1(g("cover_url")) if a > 11050 else N) if a in {800,801,803,10401,10500,11029,11054,11055,11063,11066,11067,11069,11070} else (1, t) if a in {0,700,701,703} else
                (5, f"[视频 {d}秒]" if (d := round(float(v)) if (v := g("duration")) and str(v).replace(".","",1).isdigit() else 0) else "[视频]", vi, N, po.get("skey") and ("video", vi, po["skey"]))
                if g("video", {}).get("vid") and (vi := _u1(po := g("poster", {}), "origin_url_list")) else (0, t or pd or "[系统消息]") if a >= 100000 else
                (0, t or f"[语音 {round(dv/1000)}秒]", N, _u1(rv)) if (rv := g("resource_url")) and (dv := g("duration")) else (1, t) if t else (0, pd or dn or s[:200])), N, N, N)[:5]
    if not (t := (s if t is N else t) or (s if mt == 1 else "")): return N
    with _S:
        if m.q.s and m.q.h and _T(rj := _J.loads(m.q.h)) is dict:
            rf = _jd({"server_id": str(m.q.s), "sec_uid": rj.get("refmsg_sec_uid") or "", **{k: rj.get(k) or "" for k in "content nickname refmsg_content".split()}})
    sn = users.get(u := str(m.u or ""), ("",))[0] or ("__self__" if my_uid and u == my_uid else "")
    return (f"srv_{ms}", u or _md5(sn or "unknown")[:12], sn, t, mt, im, m.s >> 32, m.f, _jd({"server_id": ms, "awe_type": a, "visible": m.v, "is_recalled": m.r, "content_json": s}), rf, ms, vu, md)
class WebChatScraper:
    def __init__(self, discovery_mode=False, name_filter=None, incremental=False, download_images=False):
        self.discovery_mode, self.name_filter, self.incremental, self.download_images = discovery_mode, name_filter, incremental, download_images
        self.pw = self.context = self.page = self._d = self._h = self._ws = self._wd = None
        c = max(1, min(256, int(v) if (v := os.getenv("CONCURRENCY", "").strip()).isdigit() else 240))
        self._uid, self._seq, self._u, self._n, self._a, self._wp, self._i, self._g, self._c, self._m = self._k().get("my_uid", ""), 10000, {}, {}, False, 0, 0, [], c, _A.Semaphore(c)
    def _k(self, d=None):
        with _S: return _J.loads(_CF.read_bytes()) if d is None else _CF.write_bytes(_J.dumps(d))
        return {}
    async def _br(self, hl=None):
        if not self.context:
            from playwright.async_api import async_playwright
            self.pw = await async_playwright().start()
            self.context = await self.pw.chromium.launch_persistent_context(USER_DATA_DIR, headless=_hl() if hl is None else hl,
                viewport={"width": 1400, "height": 900}, locale="zh-CN", args=["--disable-blink-features=AutomationControlled"])
            self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        return self.page
    async def launch(self, browser=False):
        self._d = db = _P(USER_DATA_DIR).mkdir(parents=True, exist_ok=True) or _M.init_db() or _M.get_db()
        self._u = {u: (n or "", a or "", "") for u, n, a in db.execute("SELECT uid,nickname,avatar_url FROM users")}
        self._n = {**{c["conv_id"]: c["remark"] for c in self._k().get("convs", []) if c.get("remark")}, **dict(db.execute("SELECT conv_id,name FROM conversations WHERE name!=''"))}
        (browser or self.discovery_mode) and await self._br()
    async def wait_for_login(self):
        mt = lambda: next((p.stat().st_mtime for r in ("Default/Network/Cookies", "Default/Cookies") if (p := _P(USER_DATA_DIR) / r).exists()), 0.0)
        async def rd(): return {x["name"]: x["value"] for x in await self.context.cookies([_D0, _D1])}
        c, m0, sid = self._k(), mt(), "sessionid"
        cks = await rd() if self.context else (ck if m0 and c.get("mtime") == m0 and sid in (ck := c.get("cookies", {})) else {})
        for hl in (True,)[:not self.context and bool(m0)] + (False,)[:not _hl()]:
            if sid in cks: break
            await ((await self._br(False)).goto(_D0, **_DU) if not hl else self._br(True))
            for _ in range(1 if hl else 180):
                if sid in (cks := await rd()) or hl or await _SL(1): break
            (hl and await self.close(True), sid in cks and self._k({**c, "mtime": mt(), "cookies": cks}))
        if sid in cks and not self._h: self._h = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=self._c + 48, family=socket.AF_INET, ttl_dns_cache=300),
            headers={**_HD, "Cookie": "; ".join(f"{k}={v}" for k, v in cks.items())}, read_bufsize=262144, timeout=_TO(total=25))
        return sid in cks
    async def navigate_to_chat(self): await (await self._br()).goto(CHAT_URL, **_DU)
    async def run_discovery(self, duration=60): return (await self.navigate_to_chat(), await _SL(duration)) and None
    async def close(self, browser_only=False):
        for o, m in ((not browser_only and self._h, "close"), (self.context, "close"), (self.pw, "stop")):
            if o: await getattr(o, m)()
        self.context = self.page = self.pw = None
        if not browser_only: self._h = self._d = (self._g and (await _G(*self._g, return_exceptions=True), self._g.clear()), self._d and self._d.close()) and None
    async def _rpc(self, ep, cmd, pairs, inbox=0, hedge=False):
        self._seq, tag, wt = self._seq + 1, 1000 if cmd == 1001 else cmd, _A.wait
        body = _pfs({1: cmd, 2: self._seq, 3: "0.1.8", 4: "", 5: 3, 6: inbox, 7: "fef1a80:p/lzg/store", 8: _pf(tag, _pfs(pairs)), 9: "0", 11: "douyin_pc", 14: "360000", 18: 1, 21: "douyin_web"})
        async def _post():
            async with self._h.post(f"{_D1}/v1/{ep}", data=body, headers=_PH) as r: return r.status, await r.read() if r.status == 200 else b""
        for i in range(4):
            if self._a: return 401, None
            st, raw, self._i = 0, b"", self._i + 1
            with _S:
                if hedge and not i:
                    d, _ = await wt({t1 := _K(_post())}, timeout=0.52)
                    while not d and self._i > 8: d, _ = await wt({t1}, timeout=0.06)
                    d, p = await wt({t1, _K(_post())}, return_when=_A.FIRST_COMPLETED) if not d else (d, ())
                    st, raw = (self._g.extend(p), d.pop().result() if d else await t1)[1]
                else: st, raw = await _post()
            self._i -= 1
            if st in (401, 403): return (setattr(self, "_a", True), _CF.unlink(missing_ok=True), (st, None))[2]
            if st == 200 and raw and (env := _Env.FromString(raw)).HasField("c"):
                self._uid = str(env.u) if env.u else self._uid
                return env.c, getattr(env.b, f"p{tag}") if not env.c else None
            await _SL(min(5.0, 1.5 * (i + 1)) if st == 429 else 0.2 * (i + 1))
        return -1, None
    async def _dl(self, u, k):
        if "/" not in k:
            if (h := next((r for e in ("webp", "jpg", "png") if (_MD / (r := f"avatars/{k}.{e}")).exists()), None)) or not u.startswith("http"): return h or (u if u.startswith("avatars/") else None)
            k = f"avatars/{k}.{'webp' if '.webp' in u else 'png' if '.png' in u else 'jpg'}"
        if (p := _MD / k).exists(): return k
        with _S:
            async with self._h.get(u, timeout=_TO(total=3)) as r:
                if r.status == 200 and len(d := await r.read()) > 100: return _wb(p, d) and k
    async def _ru(self, pairs):
        if not (todo := [*{su for u, su in pairs if u and su and u not in self._u}]): return
        async def _one(b):
            with _S:
                async with self._h.post(f"{_D0}/aweme/v1/web/im/user/info/?device_platform=webapp&aid=6383&channel=channel_pc_web", data={"sec_user_ids": _jd(b)}) as r:
                    if r.status == 200: return (await r.json()).get("data")
        us = [(str(u["uid"]), u, _u1(u.get("avatar_thumb")) or "") for g in await _G(*(_one(todo[i:i + 50]) for i in range(0, len(todo), 50))) for u in (g or ()) if u.get("uid")]
        rows = [(uid, u.get("nickname") or "", al or au, u.get("unique_id") or "") for (uid, u, au), al in zip(us, await _G(*(self._dl(au, uid) for uid, _, au in us)))]
        rows and (self._u.update({uid: (n, av, u.get("remark_name") or "") for (uid, n, av, _), (_, u, _) in zip(rows, us)}),
            self._ws([(_M.upsert_user, r) for r in rows], len(rows)) if self._ws else [_M.upsert_user(self._d, *r) for r in rows])
    def _en(self, c):
        if "_n" not in c: return (c.get("conv_type") == 1 and (u := self._u.get(c.get("peer_uid", ""))) and c.update(avatar_url=u[1] or c.get("avatar_url", ""))) or c
        cid, ct, me = c["conv_id"], c["conv_type"], self._uid
        dbn, g, pu = self._n.get(cid, ""), ct == 2, [u for u, _ in c["parts"]] or (cid.split(":")[2:] if ct == 1 and ":" in cid else [])
        peer, lm, u = (p0 := ((op := [x for x in pu if x and x != me]) or pu or [""])[0]), max(c["_e"], key=lambda x: x.s) if c["_e"] else None, (ct == 1 and self._u.get(p0)) or ("", "", "")
        n, r = (n := (c["_n"] if g else u[0]) or dbn or cid), ("" if g else u[2] or (dbn if dbn != n else ""))
        return c.update(peer_uid=peer, nickname=n, remark=r, name=r or n, avatar_url=c["_i"] if g else u[1], part_uids=[me, *op] if me else pu,
            time=time.strftime("%Y/%m/%d %H:%M", time.localtime(lm.s >> 32)) if lm and lm.s else "", preview=cls[3][:60] if lm and (cls := _classify(lm, self._u, me)) else "") or c
    async def _cv(self, cb=None, mts=0, full=False):
        seen, out, uts, dcur, ncs, ca, par, q = set(), [], [], [], set(), self._k(), full or not self.incremental, self._d.execute
        cuts = (ca.get("init_cuts") or [d and int(time.time() * 1e6) - d * 864 * 10**8 for d in (0,15,35,50,58,65,78,95,115,145,185,235,310,420)]) if par else [0]
        async def _win(cw, fc, st=False):
            while not self._a:
                code, r = await self._rpc(*(("stranger/get_conversation_list", 1001, {1: 0, 2: 50, 3: 1}) if st else ("message/get_message_by_init", 2043, {1: cw, 2: 1} if cw else {2: 0})), 1)
                if code != 0 or not r: break
                not st and ((not cw and not dcur and dcur.extend((r.a, r.b, r.d))), r.h and r.n and r.c and ncs.add(r.n))
                if pg := [{"conv_id": cid, "short_id": ci.s, "conv_type": ci.t or 1, "_n": "" if st else _b2s(ci.o.n), "_i": "" if st else _b2s(ci.o.i),
                    "last_f4": max([1 if st else ci.z.f, *(m.f for m in x.m)]), "parts": [[str(p.u), _b2s(p.s)] for p in (x.p if st else ci.p.i)], "_e": [*x.m]}
                    for x in r.c if (ci := x if st else x.i) and (cid := _b2s(ci.c)) and cid not in seen and not seen.add(cid)]:
                    uts.append(ut := _K(self._ru([p for c in pg for p in c["parts"]])))
                    if out.extend(pg) or cb: await cb(pg, ut)
                if (st or not r.h or not r.n or r.n == cw or (fc and r.n <= fc) or ((cw := r.n) and not par and pg and cw // 1e6 < mts - 60
                    and all(q(f"SELECT 1{_FM}msg_id=?", (f"srv_{max(m.s for m in e)}",)).fetchone() for c in pg[-3:] if (e := c["_e"])))): break
        await _G(_win(0, 0, True), *(_win(a, b) for a, b in zip(cuts, cuts[1:] + [0])))
        enr = (await _G(*uts), not cb and self._d.commit()) and [self._en(c) for c in out]
        if not self._a and (cs := [{k: v for k, v in c.items() if k[0] != "_"} for c in enr]) is not None:
            self._k({**ca, "my_uid": self._uid, **({"delta_cur": dcur} if dcur else {}), **({"full_convs": True, "convs": cs, **({"init_cuts": [0] + sorted(ncs, reverse=True)[:13]} if ncs else {})}
                if full or par and not self.name_filter else {"convs": [*{c["conv_id"]: c for c in ca["convs"] + cs}.values()]} if cs and ca.get("convs") else {})})
        if self._a and not cb: raise RuntimeError(_AE)
        return enr
    async def list_conversations(self): return await self._cv(full=True)
    async def _wk(self, cid, ct, sid, cur, fl=0, st=0, mp=9999, lm=150):
        acc, hm = [], 1
        while hm and cur > fl and mp and not self._a:
            for i in range(5):
                async with self._m: code, pb = await self._rpc("message/get_by_conversation", 301, {1: cid, 2: ct, 3: sid, 4: 1, 5: cur, 6: lm}, hedge=bool(self.name_filter))
                if code == 0 or self._a or (lm := max(50, lm // 2)) < 0: break
                (code != 500 or i >= 2) and await _SL(0.2 * (i + 1))
            if code != 0 or not pb: return acc, 0, False
            pg, pv, cur, hm, mp = [*pb.m], cur, pb.n, pb.h, mp - 1
            if acc.extend(m for m in pg if m.f >= fl) or not pg or (st and any(m.s and m.s >> 32 <= st for m in pg)) or not (fl < cur < pv): return acc, hm if pg else 0, True
        return acc, hm, True
    async def _ms(self, c, dc, dts):
        cid, ct, sid, bs, nf, si = c["conv_id"], c["conv_type"], int(c["short_id"] or 0), {m.s: m for m in c.get("_e") or () if m.s}, bool(self.name_filter), self.incremental
        if not sid or (not bs and not c.get("last_f4", 1) and not nf): return [*bs.values()]
        inc, spec, ok, bv, W = si and dc, not bs and not si and c.get("last_f4", 0) > _FL, True, bs.values, 10000
        lim = 128 if nf else (100 if sum(len(m.j) for m in bv()) > 1200 * len(bs) else 160)
        w, lo_m = (lambda cur, fl=0, st=0, mp=9999, lm=lim: self._wk(cid, ct, sid, cur, fl, st, mp, lm)), (lambda: min(bv(), key=lambda x: x.f))
        if not bs and not spec:
            pg, hm, ok = await w(10**16, 0, dts if inc else 0, 1)
            if not ok or bs.update({m.s: m for m in pg}) or not pg or not hm or (inc and any(m.s and m.s >> 32 <= dts for m in pg)): return ok and [*bv()]
        elif inc and bs and (hi := f"srv_{max(bs)}") and (lo := f"srv_{lo_m().s}") in (h := {r[0] for r in self._d.execute(f"SELECT msg_id{_FM}msg_id IN (?,?)", (hi, lo))}):
            return None if hi in h else [*bv()]
        if spec or min((m.k for m in bv() if m.k), default=0) != 1:
            st0, ws, top = lim * W, 80 if nf else (56 if lim == 100 else 40), (c["last_f4"] // W if spec else (lo_m().f + W - 1) // W) * W
            while ok and not self._a and (inc or (top > _FL and (sl := [(st, 0 if (sf := st - st0) <= _FL else sf) for k in range(ws) if (st := top - k * st0) > _FL]))):
                res = await _G(*([w(lo_m().f, 0, dts)] if inc else ([w(10**16, top, lm=20)] if spec and not bs else []) + [w(st, sf) for st, sf in sl]))
                (ok := all(r[2] for r in res)) and bs.update({m.s: m for acc, _, _ in res for m in acc})
                if inc or (top := sl[-1][1]) <= 0 or (len(res) >= 2 and not any(r[0] or r[1] for r in res[-2:])): break
        return ok and not self._a and [*bv()]
    def _wc(self, ops, n, cold):
        if not (db := self._wd): self._wd = (db := _M.get_db(), cold and db.executescript("PRAGMA synchronous=OFF;PRAGMA temp_store=MEMORY;PRAGMA cache_size=-32000;"))[0]
        for x in ops or (): x and ((db.executemany if _T(x[1]) is list else db.execute)(*x) if _T(x[0]) is str else x[0](db, *x[1]))
        self._wp = 0 if (ops is None or self._wp + n >= 10000) and db.commit() is None else self._wp + n
        ops is None and setattr(self, "_wd", (cold and db.execute("PRAGMA synchronous=NORMAL")) and None or db.close())
    async def extract_all(self):
        t0, fp, ca, lp, q = time.time(), [x.strip() for x in (self.name_filter or "").split(",") if x.strip()], self._k(), _A.get_running_loop(), self._d.execute
        (mts, tot), st, ts, wf, inc, us = (qsig := lambda: q("SELECT IFNULL(MAX(timestamp),0),COUNT(*) FROM messages").fetchone())(), [0] * 5, [], [], self.incremental, self._u
        cold, match, seq_op = not tot, lambda c: not fp or any(x in c.get(k, "") for k in ("nickname", "name", "remark") for x in fp), _SQ if _M.sqlite3.sqlite_version_info >= (3, 33) else _reseq
        async def _handle(c, ut=None):
            if fp and ((ut and "_n" in c and await ut) or not match(self._en(c))): return
            cid, st[4], (dc, dts) = (c0 := c["conv_id"]), st[4] + 1, (0, 0) if cold else q(f"SELECT COUNT(*),IFNULL(MAX(timestamp),0){_FM}conv_id=?", (c0,)).fetchone()
            rm = (await self._ms(c, dc, dts), ut and await ut)[0]
            if _T(rm) is not list:
                st[1 if rm is None else 2] += 1
                return
            cb, av = cid.encode(), await self._dl(self._en(c).get("avatar_url", ""), f"conv_{cid.replace(':', '_').replace('/', '_')}")
            ex = dict(q(f"SELECT msg_id,ref_msg{_FM}conv_id=?", (cid,))) if dc else {}
            ps = [p for m in rm if (not m.c or m.c == cb) and (not dc or (i := f"srv_{m.s}") not in ex or (m.q.s and not ex.get(i))) and (p := _classify(m, us, self._uid))]
            jobs = {p[0]: self._dl(p[11], f"voice/{p[10]}.mpeg") if p[11] else _A.to_thread(*((_save_emoji, md[1], _MD / "emoji")
                if (md := p[12])[0] == "emoji" else (_save_image, md[1], md[2], p[10], _MD / "images"))) for p in ps if p[0] not in ex and (p[11] or self.download_images and p[12])}
            lm = {m: r for m, r in zip(jobs, await _G(*jobs.values(), return_exceptions=True)) if _T(r) is str} if jobs else {}
            ad, rows = sum(p[0] not in ex for p in ps), [(p[0], cid, *p[1:6], lm.get(p[0]), p[6], p[7] if dc else i, *p[8:10]) for i, p in enumerate(ps if dc else sorted(ps, key=lambda p: p[7]), 1)]
            self._ws([(_M.upsert_conversation, (cid, c["conv_type"], c["name"], c.get("part_uids"), av or None)), (_SM, rows),
                dc and ad and not inc and (_SU, [(m.f, f"srv_{m.s}") for m in rm if m.s]), dc and ad and (seq_op, (cid,)), ad and (_M.update_conversation_stats, (cid,))], len(rows) + 1)
            st[3], st[0] = st[3] + ad, st[0] + 1
        with _cf.ThreadPoolExecutor(1) as ex:
            self._ws, dd, ndc, cv = (lambda o, n=0: wf.append(lp.run_in_executor(ex, self._wc, o, n, cold))), False, None, ca.get("convs", [])
            if inc and not fp and tot and (dc := ca.get("delta_cur")) and (cm := {c["conv_id"]: c for c in cv}):
                uc, ci, f7, ch, okd = max(0, (mts - 60) * 10**6) if (rw := not (sg := ca.get("delta_sig")) or mts < sg[0] or tot < sg[1]) else dc[0], dc[1], dc[2], {}, True
                for _ in range(20):
                    code, dr = await self._rpc("message/get_user_message", 2048, {1: uc, 2: ci, 4: f7, 5: ""}, 1)
                    if not (okd := code == 0 and dr and not any((v := cm.get(_b2s(x.c))) is None or (p := v.get("peer_uid")) and p not in us for x in dr.u.c)): break
                    pu, uc, ci, f7 = uc, dr.u.n or (dc[0] if rw else uc), dr.c.n or ci, dr.f.n or f7
                    if [ch.setdefault(_b2s(x.c), {}).update({m.s: m for m in x.m if m.s}) for x in dr.u.c] is None or not dr.u.h or uc == pu: break
                if okd: dd, ndc, ts = True, [uc, ci, f7], [_K(_handle({**cm[k], "_e": [*mm.values()]})) for k, mm in ch.items()]
            if not dd and not self._a:
                if fp and ca.get("full_convs") and (hits := [c for c in cv if match(c)]) and all(not (p := c.get("peer_uid")) or p in us or (c.get("conv_type") == 1 and c.get("parts")) for c in hits):
                    ts = (ut := _K(self._ru([p for c in hits for p in c.get("parts", ())]))) and [_K(_handle(c, ut)) for c in hits]
                else: await self._cv(cb=lambda pg, ut: _SL(0, [ts.append(_K(_handle(c, ut))) for c in pg]), mts=mts)
            self._ws = (await _G(*ts), wf and (self._ws(None), await _G(*wf))) and None
        if self._a: raise RuntimeError(_AE)
        with _S: st[3] and q("PRAGMA wal_checkpoint(TRUNCATE)")
        not fp and not st[2] and (u := {**(cn := self._k()), "delta_sig": list(qsig() if st[3] else (mts, tot)), **({"delta_cur": ndc} if ndc else {})}) != cn and self._k(u)
        print(f"[+] 采集完成: 会话={st[4]} 更新={st[0]} 跳过={st[1]} 失败={st[2]} 新增={st[3]} 耗时={time.time() - t0:.2f}s")
