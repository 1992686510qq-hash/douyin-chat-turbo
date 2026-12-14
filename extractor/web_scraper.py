"""Pure-Python Douyin IM scraper."""
import asyncio as _A, concurrent.futures as _cf, contextlib, hashlib, io, os, pathlib, socket, sys, time, urllib.parse, urllib.request, aiohttp, orjson as _J, extractor.models as _M
import google.protobuf.descriptor_pb2 as _dpb, google.protobuf.descriptor_pool as _dpl, google.protobuf.message_factory as _mf, google.protobuf.internal.encoder as _pe
_D0, _D1, _P, _S, _TO = "https://www.douyin.com", "https://imapi.douyin.com", pathlib.Path, contextlib.suppress(Exception), aiohttp.ClientTimeout
CHAT_URL, _FLOOR, _UINFO = f"{_D0}/chat?isPopup=1", 1672502400000000, f"{_D0}/aweme/v1/web/im/user/info/?device_platform=webapp&aid=6383&channel=channel_pc_web"
USER_DATA_DIR, _MEDIA, _CACHE = str((_D := _P(__file__).resolve().parents[1] / "data") / "browser_profile"), _D / "media", _D / "browser_profile/.api_session_cache.json"
_HDRS = {"Referer": CHAT_URL, "Origin": _D0, "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0.0.0 Safari/537.36"}
_PB, _BOPTS = "application/x-protobuf", {"viewport": {"width": 1400, "height": 900}, "locale": "zh-CN", "args": ["--disable-blink-features=AutomationControlled"]}
_SQL_M = "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET ref_msg=IFNULL(NULLIF(ref_msg,''),excluded.ref_msg)"
_SQL_SEQ = "WITH r AS (SELECT msg_id i,ROW_NUMBER() OVER (ORDER BY seq) n FROM messages WHERE conv_id=?) UPDATE messages SET seq=n FROM r WHERE msg_id=i"
with _S: os.name == "nt" and [s.reconfigure(errors="replace") for s in (sys.stdout, sys.stderr)]
_PS = ("R:s=i1,h=b2 M:c=b1,s=i3,f=i4,u=i7,j=b8,r=i11,v=i12,k=i17,q=R18 P:m=*M1,n=i2,h=i3 U:u=i1,s=b5 K:i=*U1 C:n=b5,i=b7 S:f=i5 "
    "I:c=b1,s=i2,t=i3,p=K6,o=C50,z=S51 V:i=I1,m=*M2 L:c=*V1,h=i2,n=i3,a=i4,b=i6,d=i7 G:s=i1,m=*M3,c=b4,p=*U5,t=i6 H:c=*G4 "
    "J:m=*M2,c=b5 N:n=i1,c=*J2,h=i3 O:n=i3 Q:u=N1,c=O2,f=O4 B:p301=P301,p1000=H1000,p2043=L2043,p2048=Q2048 E:c=i3,b=B6,u=i13")
_Env = [(_dp := _dpl.DescriptorPool()).AddSerializedFile(_dpb.FileDescriptorProto(name="m", syntax="proto2", message_type=[{"name": nm, "field": [
    {"name": fn, "number": int((k := r.lstrip("*"))[1:]), "label": 3 if r[0] == "*" else 1, "type": {"i": 3, "b": 12}.get(k[0], 11), **({} if k[0] in "ib" else {"type_name": k[0]})}
    for fn, r in (x.split("=") for x in fs.split(","))]} for nm, fs in (b.split(":") for b in _PS.split())]).SerializeToString()), _mf.GetMessageClass(_dp.FindMessageTypeByName("E"))][1]
_vb, _hl, _b2s = _pe._VarintBytes, lambda: os.getenv("HEADLESS", "").lower() == "true", lambda b: b.decode("utf-8", "replace")
_pf = lambda n, v: _vb(n << 3) + _vb(v) if type(v) is int else _vb(n << 3 | 2) + _vb(len(b := v.encode() if type(v) is str else v)) + b
_pfs, _u1 = (lambda ps: b"".join(_pf(k, v) for k, v in ps)), (lambda o, k="url_list": ul[0] if type(o) is dict and (ul := o.get(k)) and type(ul[0]) is str else None)
_EA, _EB, _EC = _pfs(((3,"0.1.8"),(4,""),(5,3))), _pf(7, "fef1a80:p/lzg/store"), _pfs(((9,"0"),(11,"douyin_pc"),(14,"360000"),(18,1),(21,"douyin_web")))
_fetch = lambda u, t=20: urllib.request.urlopen(urllib.request.Request(u, headers=_HDRS), timeout=t).read()
def _save_emoji(url, emoji_dir):
    p = urllib.parse.urlparse(url).path
    dst = _P(emoji_dir) / (fn := f"{hashlib.md5(p.encode()).hexdigest()[:16]}{e if (e := _P(p).suffix.lower()) in {'.jpg','.jpeg','.png','.webp','.gif'} else '.png'}")
    return None if not dst.exists() and (len(d := _fetch(url)) < 100 or dst.parent.mkdir(parents=True, exist_ok=True) or not dst.write_bytes(d)) else f"emoji/{fn}"
def _save_image(origin_url, skey_hex, server_id, img_dir, video_dir=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    vd = video_dir or _P(img_dir).parent / "videos"
    hit = next((f"{p}/{server_id}{e}" for d, p in ((img_dir, "images"), (vd, "videos")) for e in ".jpg .png .webp .gif .mp4".split() if (_P(d) / f"{server_id}{e}").exists()), None)
    if hit or len(raw := _fetch(origin_url)) < 28: return hit
    b = AESGCM(bytes.fromhex(skey_hex)).decrypt(raw[:12], raw[12:], None)
    heif = b[4:8] == b"ftyp" and b[8:12] in b"heic heix mif1 msf1 hevc hevx heim heis hevm hevs".split()
    ext = ".png" if b[:4] == b"\x89PNG" else ".webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else ".gif" if b[:3] == b"GIF" else ".mp4" if b[4:8] == b"ftyp" and not heif else ".jpg"
    if heif:
        import pillow_heif
        b = pillow_heif.open_heif(b).to_pillow().convert("RGB").save(buf := io.BytesIO(), "JPEG", quality=90) or buf.getvalue()
    p = _P(vd if ext == ".mp4" else img_dir) / f"{server_id}{ext}"
    return (p.parent.mkdir(parents=True, exist_ok=True), p.write_bytes(b)) and f"{'videos' if ext == '.mp4' else 'images'}/{server_id}{ext}"
def _classify(m, users, my_uid):
    s, a, mt, N, t, im, vu, md, rf = _b2s(m.j), -1, 1, None, None, None, None, None, None
    with _S:
        if type(cj := _J.loads(m.j)) is dict and (g := cj.get):
            a, t, pd, dn = g("aweType", -1), g("text") or g("description") or "", g("push_detail") or "", g("display_name") or ""
            mt, t, im, vu, md = ((2, t or dn or "[表情]", u := _u1(g("url")), N, u and ("emoji", u, N)) if a in {500,501,507,508,510,514,516} else
                (3, t or "[图片]", next((u for k in "large medium origin thumb".split() if (u := _u1(r, f"{k}_url_list"))), N), N,
                r.get("skey") and (o := _u1(r, "origin_url_list")) and ("image", o, r["skey"])) if a in {2702,2703,2704} and (r := g("resource_url") or {}) is not N else
                (4, (g("comment") or t or pd or g("aweme_title") if a in {10401,10500,11029} else t or a > 11050 and pd) or "[分享]", _u1(g("cover_url")) if a > 11050 else N, N, N)
                if a in {800,801,803,10401,10500,11029,11054,11055,11063,11066,11067,11069,11070} else (1, t, N, N, N) if a in {0,700,701,703} else
                (5, f"[视频 {d}秒]" if (d := round(float(v)) if (v := g("duration")) and str(v).replace(".","",1).isdigit() else 0) else "[视频]", vi, N,
                po.get("skey") and ("video", vi, po["skey"])) if (g("video") or {}).get("vid") and (vi := _u1(po := g("poster") or {}, "origin_url_list")) else
                (0, t or pd or "[系统消息]", N, N, N) if a >= 100000 else (0, t or f"[语音 {round(cj['duration']/1000)}秒]", N, _u1(rv), N)
                if (rv := g("resource_url")) and g("duration") else (1, t, N, N, N) if t else (0, pd or dn or s[:200], N, N, N))
    if not (t := (s if t is N else t) or (s if mt == 1 else "")): return N
    with _S: rf = (_J.dumps({"server_id": str(m.q.s), "sec_uid": rj.get("refmsg_sec_uid") or "", **{k: rj.get(k) or "" for k in ("content", "nickname", "refmsg_content")}}).decode()
        if m.q.HasField("s") and m.q.HasField("h") and type(rj := _J.loads(m.q.h)) is dict else N)
    sn = (users[u][0] if (u := str(m.u) if m.HasField("u") else "") in users else "") or ("__self__" if my_uid and u == my_uid else "")
    return (f"srv_{m.s}", u or hashlib.md5((sn or "unknown").encode()).hexdigest()[:12], sn, t, mt, im, m.s >> 32, m.f,
        f'{{"server_id":"{m.s}","awe_type":{a if type(a) is int else _J.dumps(a).decode()},"visible":{m.v},"is_recalled":{m.r},"content_json":{_J.dumps(s).decode()}}}', rf, str(m.s), vu, md)
class WebChatScraper:
    def __init__(self, discovery_mode=False, name_filter=None, incremental=False, download_images=False):
        self.discovery_mode, self.name_filter, self.incremental, self.download_images = discovery_mode, name_filter, incremental, download_images
        self.pw = self.context = self.page = self._db = self._http = self._ws = self._wc = None
        self._uid, self._seq, self._us, self._cn, self._ab, self._wp, self._inf, self._bg, self._c, self._sem = ((self._cache() or {}).get("my_uid", ""), 10000, {}, {}, False, 0, 0, [],
            c := max(1, min(256, int(os.getenv("CONCURRENCY", "240")))), _A.Semaphore(c))
    def _cache(self, d=None):
        with _S: return _J.loads(_CACHE.read_bytes()) if d is None else _CACHE.write_bytes(_J.dumps(d))
    async def _browser(self, hl=None):
        if not self.context:
            from playwright.async_api import async_playwright
            self.pw = await async_playwright().start()
            self.context = await self.pw.chromium.launch_persistent_context(USER_DATA_DIR, headless=_hl() if hl is None else hl, **_BOPTS)
            self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        return self.page
    async def launch(self, browser=False):
        self._db = db = _P(USER_DATA_DIR).mkdir(parents=True, exist_ok=True) or _M.init_db() or _M.get_db()
        self._us = {u: (n or "", a or "", "") for u, n, a in db.execute("SELECT uid,nickname,avatar_url FROM users")}
        self._cn = {**{c["conv_id"]: c["remark"] for c in (self._cache() or {}).get("convs", []) if c.get("remark")}, **dict(db.execute("SELECT conv_id,name FROM conversations WHERE name!=''"))}
        (browser or self.discovery_mode) and await self._browser()
    async def wait_for_login(self):
        mt = lambda: next((p.stat().st_mtime for r in ("Default/Network/Cookies", "Default/Cookies") if (p := _P(USER_DATA_DIR) / r).exists()), 0.0)
        c, m0, rd, sid = self._cache() or {}, mt(), lambda: self.context.cookies([_D0, _D1]), "sessionid"
        cks = {x["name"]: x["value"] for x in await rd()} if self.context else (c["cookies"] if m0 and c.get("mtime") == m0 and sid in c.get("cookies", {}) else {})
        for hl in ([True] if not self.context and m0 else []) + ([] if _hl() else [False]):
            if sid in cks: break
            await ((await self._browser(False)).goto(f"{_D0}/", wait_until="domcontentloaded") if not hl else self._browser(True))
            for _ in range(1 if hl else 180):
                if sid in (cks := {x["name"]: x["value"] for x in await rd()}) or hl or await _A.sleep(1): break
            (hl and await self.close(True), sid in cks and self._cache({**c, "mtime": mt(), "cookies": cks}))
        if sid in cks and not self._http: self._http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=self._c + 48, family=socket.AF_INET, ttl_dns_cache=300),
            headers={**_HDRS, "Cookie": "; ".join(f"{k}={v}" for k, v in cks.items())}, read_bufsize=262144, timeout=_TO(total=25))
        return sid in cks
    async def navigate_to_chat(self): await (await self._browser()).goto(CHAT_URL, wait_until="domcontentloaded")
    async def run_discovery(self, duration=60): return (await self.navigate_to_chat(), await _A.sleep(duration)) and None
    async def close(self, browser_only=False):
        for fn in ((self._http.close,) if not browser_only and self._http else ()) + ((self.context.close,) if self.context else ()) + ((self.pw.stop,) if self.pw else ()): await fn()
        not browser_only and self._bg and (await _A.gather(*self._bg, return_exceptions=True), self._bg.clear())
        self.context = self.page = self.pw = None
        if not browser_only: self._http = self._db = self._db and self._db.close()
    async def _rpc(self, ep, cmd, pairs, inbox=0, hedge=False):
        self._seq, tag = self._seq + 1, 1000 if cmd == 1001 else cmd
        body = _pf(1, cmd) + _pf(2, self._seq) + _EA + _pf(6, inbox) + _EB + _pf(8, _pf(tag, _pfs(pairs.items()))) + _EC
        async def _post():
            async with self._http.post(f"{_D1}/v1/{ep}", data=body, headers={"Content-Type": _PB, "Accept": _PB}) as r: return r.status, await r.read() if r.status == 200 else b""
        for att in range(4):
            if self._ab: return 401, None
            st, raw, self._inf = 0, b"", self._inf + 1
            with _S:
                if hedge and not att:
                    d, _ = await _A.wait({t1 := _A.create_task(_post())}, timeout=0.52)
                    while not d and self._inf > 8: d, _ = await _A.wait({t1}, timeout=0.06)
                    d, p = await _A.wait({t1, _A.create_task(_post())}, return_when=_A.FIRST_COMPLETED) if not d else (d, ())
                    st, raw = (self._bg.extend(p), next(iter(d)).result() if d else await t1)[1]
                else: st, raw = await _post()
            self._inf -= 1
            if st in (401, 403): return (setattr(self, "_ab", True), _CACHE.unlink(missing_ok=True)) and (st, None)
            if st == 200 and raw and (env := _Env.FromString(raw)).HasField("c"): return (env.u and setattr(self, "_uid", str(env.u))) or (env.c, getattr(env.b, f"p{tag}") if env.c == 0 else None)
            await _A.sleep(min(5.0, 1.5 * (att + 1)) if st == 429 else 0.2 * (att + 1))
        return -1, None
    async def _dl(self, url, dst, rel=None):
        if rel is None:
            if (h := next((f"avatars/{dst}.{e}" for e in ("webp","jpg","png") if (_MEDIA / f"avatars/{dst}.{e}").exists()), None)) or not url.startswith("http"):
                return h or (url if url.startswith("avatars/") else None)
            dst, rel = _MEDIA / (f := f"avatars/{dst}.{'webp' if '.webp' in url else 'png' if '.png' in url else 'jpg'}"), f
        if (p := _P(dst)).exists(): return rel
        with _S:
            async with self._http.get(url, timeout=_TO(total=3)) as r:
                if r.status == 200 and len(d := await r.read()) > 100: return (p.parent.mkdir(parents=True, exist_ok=True), p.write_bytes(d)) and rel
    async def _res_u(self, pairs):
        if not (todo := [*{su for u, su in pairs if u and su and u not in self._us}]): return
        async def _one(b):
            with _S:
                async with self._http.post(_UINFO, data={"sec_user_ids": _J.dumps(b).decode()}) as r: return (await r.json()).get("data") or [] if r.status == 200 else []
        us = [(str(u["uid"]), u, _u1(u.get("avatar_thumb")) or "") for g in await _A.gather(*(_one(todo[i:i + 50]) for i in range(0, len(todo), 50))) for u in (g or ()) if u.get("uid")]
        rows = [(uid, u.get("nickname") or "", al or au, u.get("unique_id") or "") for (uid, u, au), al in zip(us, await _A.gather(*(self._dl(au, uid) for uid, _, au in us)))]
        rows and (self._us.update({uid: (n, av, u.get("remark_name") or "") for (uid, n, av, _), (_, u, _) in zip(rows, us)}),
            self._ws([(_M.upsert_user, r) for r in rows], len(rows)) if self._ws else [_M.upsert_user(self._db, *r) for r in rows])
    def _enrich(self, c):
        if "_n" not in c: return (c.get("conv_type") == 1 and (u := self._us.get(c.get("peer_uid", ""))) and c.update(avatar_url=u[1] or c.get("avatar_url", ""))) or c
        cid, ct, dbn, me = c["conv_id"], c["conv_type"], self._cn.get(c["conv_id"], ""), self._uid
        pu = [u for u, _ in c["parts"]] or (cid.split(":")[2:] if ct == 1 and ":" in cid else [])
        peer, lm = next((u for u in pu if u and u != me), pu[0] if pu else ""), max(c["embedded"], key=lambda x: x.s) if c["embedded"] else None
        u = self._us.get(peer, ("", "", "")) if ct == 1 else ("", "", "")
        n, r = (n := (c["_n"] if ct == 2 else u[0]) or dbn or cid), ("" if ct == 2 else u[2] or (dbn if dbn != n else ""))
        return c.update(peer_uid=peer, nickname=n, remark=r, name=r or n, avatar_url=c["_i"] if ct == 2 else u[1],
            time=time.strftime("%Y/%m/%d %H:%M", time.localtime(lm.s >> 32)) if lm and lm.s else "", preview=cls[3][:60] if lm and (cls := _classify(lm, self._us, me)) else "",
            part_uids=[me, *(x for x in pu if x and x != me)] if me else pu) or c
    async def _convs(self, on_page=None, mts=0, full=False):
        seen, out, uts, dcur, ncs, cache, par, q = set(), [], [], [], set(), self._cache() or {}, full or not self.incremental, (db := self._db).execute
        cuts = (cache.get("init_cuts") or [d and int(time.time() * 1e6) - d * 864 * 10**8 for d in (0,15,35,50,58,65,78,95,115,145,185,235,310,420)]) if par else [0]
        async def _win(cw, fc, st=False):
            while not self._ab:
                code, r = await self._rpc(*(("stranger/get_conversation_list", 1001, {1: 0, 2: 50, 3: 1}) if st else ("message/get_message_by_init", 2043, {1: cw, 2: 1} if cw else {2: 0})), 1)
                if code != 0 or not r: break
                not st and ((not cw and not dcur and dcur.extend((r.a, r.b, r.d))), r.h and r.n and r.c and ncs.add(r.n))
                if pg := [{"conv_id": cid, "short_id": ci.s, "conv_type": ci.t or 1, "_n": "" if st else _b2s(ci.o.n), "_i": "" if st else _b2s(ci.o.i),
                    "last_f4": max([1 if st else ci.z.f, *(m.f for m in x.m)]), "parts": [[str(p.u), _b2s(p.s)] for p in (x.p if st else ci.p.i)], "embedded": [*x.m]}
                    for x in r.c if (ci := x if st else x.i) and (cid := _b2s(ci.c)) and cid not in seen and not seen.add(cid)]:
                    uts.append(ut := _A.create_task(self._res_u([p for c in pg for p in c["parts"]])))
                    if out.extend(pg) or on_page: await on_page(pg, ut)
                if (st or not r.h or not r.n or r.n == cw or (fc and r.n <= fc) or ((cw := r.n) and not par and pg and cw // 1e6 < mts - 60
                    and all(q("SELECT 1 FROM messages WHERE msg_id=?", (f"srv_{max(m.s for m in e)}",)).fetchone() for c in pg[-3:] if (e := c["embedded"])))): break
        await _A.gather(_win(0, 0, True), *(_win(a, b) for a, b in zip(cuts, cuts[1:] + [0])))
        enr = (await _A.gather(*uts), not on_page and db.commit()) and [self._enrich(c) for c in out]
        if not self._ab and (cs := [{k: v for k, v in c.items() if k not in ("embedded", "_n", "_i")} for c in enr]) is not None:
            self._cache({**cache, "my_uid": self._uid, **({"delta_cur": dcur} if dcur else {}), **({"full_convs": True, "convs": cs, **({"init_cuts": [0] + sorted(ncs, reverse=True)[:13]} if ncs else {})}
                if full or par and not self.name_filter else {"convs": [*{c["conv_id"]: c for c in cache["convs"] + cs}.values()]} if cs and cache.get("convs") else {})})
        if self._ab and not on_page: raise RuntimeError("认证已失效 (401/403)，请重新登录")
        return enr
    async def list_conversations(self): return await self._convs(full=True)
    async def _walk(self, cid, ct, sid, cur, floor=0, stop_ts=0, max_p=9999, lim=150):
        acc, hm = [], 1
        while hm and cur > floor and max_p > 0 and not self._ab:
            for att in range(5):
                async with self._sem: code, pb = await self._rpc("message/get_by_conversation", 301, {1: cid, 2: ct, 3: sid, 4: 1, 5: cur, 6: lim}, hedge=bool(self.name_filter))
                if code == 0 or self._ab or (lim := max(50, lim // 2)) < 0: break
                (code != 500 or att >= 2) and await _A.sleep(0.2 * (att + 1))
            if code != 0 or not pb or self._ab: return acc, 0, False
            pg, prev, cur, hm, max_p = [*pb.m], cur, pb.n, pb.h, max_p - 1
            if acc.extend(m for m in pg if m.f >= floor) or not pg or (stop_ts and min((m.s >> 32 for m in pg if m.s), default=stop_ts + 1) <= stop_ts) or not cur or cur <= floor or cur >= prev:
                return acc, hm if pg else 0, True
        return acc, hm, True
    async def _msgs(self, c, dc, dts):
        cid, ct, sid, bs, nf = c["conv_id"], c["conv_type"], int(c["short_id"] or 0), {m.s: m for m in c.get("embedded") or () if m.s}, bool(self.name_filter)
        if not sid or (not bs and not c.get("last_f4", 1) and not nf): return [*bs.values()]
        inc, spec, ok, bv = bool(self.incremental and dc), not bs and not self.incremental and c.get("last_f4", 0) > _FLOOR, True, bs.values
        lim = 128 if nf else (100 if sum(len(m.j) for m in bv()) > 1200 * len(bs) else 160)
        w, lo_m = (lambda cur, fl=0, st=0, mp=9999, lm=lim: self._walk(cid, ct, sid, cur, fl, st, mp, lm)), (lambda: min(bv(), key=lambda x: x.f))
        if not bs and not spec:
            pg, hm, ok = await w(10**16, 0, dts if inc else 0, 1)
            if not ok or bs.update({m.s: m for m in pg}) or not pg or not hm or (inc and min((m.s >> 32 for m in pg if m.s), default=dts + 1) <= dts): return False if not ok else [*bv()]
        elif inc and bs and (hi := f"srv_{max(bs)}") and (lo := f"srv_{lo_m().s}"):
            if lo in (h := {r[0] for r in self._db.execute("SELECT msg_id FROM messages WHERE msg_id IN (?,?)", (hi, lo))}): return None if hi in h else [*bv()]
        if spec or min((m.k for m in bv() if m.k), default=0) != 1:
            st0, ws, top = lim * 10000, 80 if nf else (56 if lim == 100 else 40), (c["last_f4"] // 10000 if spec else (lo_m().f + 9999) // 10000) * 10000
            while ok and not self._ab and (inc or (top > _FLOOR and (sl := [(st, 0 if st - st0 <= _FLOOR else st - st0) for k in range(ws) if (st := top - k * st0) > _FLOOR]))):
                res = await _A.gather(*([w(lo_m().f, 0, dts)] if inc else ([w(10**16, top, lm=20)] if spec and not bs else []) + [w(st, sf) for st, sf in sl]))
                (ok := all(r[2] for r in res)) and bs.update({m.s: m for acc, _, _ in res for m in acc})
                if inc or (top := sl[-1][1]) <= 0 or (len(res) >= 2 and not any(r[0] or r[1] for r in res[-2:])): break
        return [*bv()] if ok and not self._ab else False
    def _wcom(self, ops, n, cold):
        if not (db := self._wc): self._wc = (db := _M.get_db(), cold and db.executescript("PRAGMA synchronous=OFF;PRAGMA temp_store=MEMORY;PRAGMA cache_size=-32000;"))[0]
        for f, a in ops or (): (db.executemany if type(a) is list else db.execute)(f, a) if type(f) is str else f(db, *a)
        self._wp = 0 if (ops is None or self._wp + n >= 10000) and db.commit() is None else self._wp + n
        ops is None and setattr(self, "_wc", (cold and db.execute("PRAGMA synchronous=NORMAL")) and None or db.close())
    async def extract_all(self):
        t0, fp, cache, lp, db, tk = time.time(), [x.strip() for x in (self.name_filter or "").split(",") if x.strip()], self._cache() or {}, _A.get_running_loop(), self._db, _A.create_task
        (mts, tot), st, tasks, wf, inc, us = (qsig := lambda: db.execute("SELECT IFNULL(MAX(timestamp),0),COUNT(*) FROM messages").fetchone())(), [0] * 5, [], [], self.incremental, self._us
        cold, match = not tot, lambda c: not fp or any(x in c.get(k, "") for k in ("nickname", "name", "remark") for x in fp)
        async def _handle(c, ut=None):
            if fp and ((ut and "_n" in c and await ut) or not match(self._enrich(c))): return
            cid, (dc, dts) = c["conv_id"], (0, 0) if cold else db.execute("SELECT COUNT(*),IFNULL(MAX(timestamp),0) FROM messages WHERE conv_id=?", (c["conv_id"],)).fetchone()
            rmsgs = (st.__setitem__(4, st[4] + 1), await self._msgs(c, dc, dts), ut and await ut)[1]
            if type(rmsgs) is not list: return st.__setitem__(k := 1 if rmsgs is None else 2, st[k] + 1)
            cb, av = cid.encode(), await self._dl(self._enrich(c).get("avatar_url", ""), f"conv_{cid.replace(':', '_').replace('/', '_')}")
            ex = dict(db.execute("SELECT msg_id,ref_msg FROM messages WHERE conv_id=?", (cid,))) if dc else {}
            ps = [p for m in rmsgs if (not m.c or m.c == cb) and (not dc or (i := f"srv_{m.s}") not in ex or (m.HasField("q") and not ex.get(i))) and (p := _classify(m, us, self._uid))]
            jobs = {p[0]: self._dl(p[11], _MEDIA / (r := f"voice/{p[10]}.mpeg"), r) if p[11] else _A.to_thread(*((_save_emoji, md[1], _MEDIA / "emoji")
                if (md := p[12])[0] == "emoji" else (_save_image, md[1], md[2], p[10], _MEDIA / "images"))) for p in ps if p[0] not in ex and (p[11] or self.download_images and p[12])}
            lm = {m: r for m, r in zip(jobs, await _A.gather(*jobs.values(), return_exceptions=True)) if type(r) is str} if jobs else {}
            ad, rows = (len(ps) if not dc else sum(1 for p in ps if p[0] not in ex),
                [(p[0], cid, *p[1:6], lm.get(p[0]), p[6], i if not dc else p[7], *p[8:10]) for i, p in enumerate(sorted(ps, key=lambda p: p[7]) if not dc else ps, 1)])
            self._ws([(_M.upsert_conversation, (cid, c["conv_type"], c["name"], c.get("part_uids"), av or None)), (_SQL_M, rows),
                *(([("UPDATE messages SET seq=? WHERE msg_id=?", [(m.f, f"srv_{m.s}") for m in rmsgs if m.s])] if not inc else []) + [(_SQL_SEQ, (cid,))] if dc and ad else []),
                *([(_M.update_conversation_stats, (cid,))] if ad else [])], len(rows) + 1)
            st[3], st[0] = st[3] + ad, st[0] + 1
        with _cf.ThreadPoolExecutor(1) as ex:
            self._ws, dd, ndc = (lambda o, n=0: wf.append(lp.run_in_executor(ex, self._wcom, o, n, cold))), False, None
            if inc and not fp and not cold and (dc := cache.get("delta_cur")) and (cm := {c["conv_id"]: c for c in cache.get("convs", [])}):
                uc, ci, f7, ch, okd = max(0, (mts - 60) * 10**6) if (rw := not (sg := cache.get("delta_sig")) or mts < sg[0] or tot < sg[1]) else dc[0], dc[1], dc[2], {}, True
                for _ in range(20):
                    code, dr = await self._rpc("message/get_user_message", 2048, {1: uc, 2: ci, 4: f7, 5: ""}, 1)
                    if not (okd := code == 0 and dr and not self._ab and not any((v := cm.get(_b2s(x.c))) is None or (p := v.get("peer_uid")) and p not in us for x in dr.u.c)): break
                    pu, uc, ci, f7 = uc, dr.u.n or (dc[0] if rw else uc), dr.c.n or ci, dr.f.n or f7
                    if [ch.setdefault(_b2s(x.c), {}).update({m.s: m for m in x.m if m.s}) for x in dr.u.c] is None or not dr.u.h or uc == pu: break
                if okd and not self._ab: dd, ndc, tasks = True, [uc, ci, f7], [tk(_handle({**cm[k], "embedded": [*mm.values()]})) for k, mm in ch.items()]
            if not dd and not self._ab:
                if (fp and cache.get("full_convs") and (hits := [c for c in cache.get("convs", []) if match(c)])
                    and all(not c.get("peer_uid") or c["peer_uid"] in us or (c.get("conv_type") == 1 and c.get("parts")) for c in hits)):
                    tasks = [tk(_handle(c, ut)) for ut in (tk(self._res_u([p for c in hits for p in c.get("parts", ())])),) for c in hits]
                else: await self._convs(on_page=lambda pg, ut: _A.sleep(0, [tasks.append(tk(_handle(c, ut))) for c in pg]), mts=mts)
            self._ws = (await _A.gather(*tasks), wf and (self._ws(None), await _A.gather(*wf))) and None
        if self._ab: raise RuntimeError("认证已失效 (401/403)，请重新登录")
        with _S: st[3] and db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        not fp and not st[2] and (u := {**(cn := self._cache() or {}), "delta_sig": list(qsig() if st[3] else (mts, tot)), **({"delta_cur": ndc} if ndc else {})}) != cn and self._cache(u)
        print(f"[+] 采集完成: 会话={st[4]} 更新={st[0]} 跳过={st[1]} 失败={st[2]} 新增={st[3]} 耗时={time.time() - t0:.2f}s")
