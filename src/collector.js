// Colector que se ejecuta DENTRO de una pestaña de Chrome con resultados.29neleccionesgenerales.es
// Lee el backend oficial como hace la propia web y guarda cada ronda como JSON directamente en
// la carpeta elegida (raw\inbox) con la File System Access API; nunca descarga nada.
// Modo suave: una ronda cada 5 min, Senado cada 3 rondas y, si la web pide la comprobación
// anti-robots (HTTP 202 / x-amzn-waf-action: challenge), se para 15 min en vez de insistir.
(() => {
  const B = '/backend-difu';
  const EVERY_MS = 5 * 60000, SEN_EVERY = 3, PAUSE_MS = 15 * 60000;
  const P = x => (x && typeof x === 'object' && 'pro' in x) ? x.pro : x;
  const st = window.__elec = window.__elec || { round: 0, lastEnv: {}, busy: false, baseSent: false, log: [] };
  const log = m => { st.log.push(new Date().toLocaleTimeString() + ' ' + m); st.log = st.log.slice(-50); };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  class Blocked extends Error { }
  const get = async u => {
    for (let i = 0; i < 2; i++) {
      let r;
      try { r = await fetch(B + u, { cache: 'no-store' }); } catch (e) { await sleep(3000 * (i + 1)); continue; }
      if (r.status === 202 || r.headers.get('x-amzn-waf-action')) throw new Blocked('la web pide comprobación anti-robots');
      if (r.status === 200) { try { return await r.json(); } catch (e) { } }
      await sleep(3000 * (i + 1));
    }
    return null;
  };

  function compactEsc(e) {
    if (!e) return null;
    const o = { ce: P(e.censoNocheEscrutado), me: P(e.mesasEscrutadas), b: P(e.votosBlancos), n: P(e.votosNulos), v: P(e.votosValidos), t: P(e.votosTotales), p: {} };
    for (const x of e.partidos || []) {
      const v = P(x.votos); if (v) o.p[x.codigo] = v;
      if (x.candidatos && x.candidatos.length) { o.c = o.c || {}; o.c[x.codigo] = x.candidatos.map(c => [c.codigo ?? c.orden ?? null, c.nombre ?? '', P(c.votos) ?? 0, P(c.electo) ?? P(c.cargos) ?? null]); }
      const k = P(x.cargos); if (k) { o.s = o.s || {}; o.s[x.codigo] = k; }
    }
    return o;
  }
  function compactAnt(a) { // 2023 (definitivo) con el código 2026 equivalente
    if (!a || !a.length) return null;
    const e = a.find(z => z.convocatoria === '07-23') || a[0];
    const o = { ce: e.censoNocheEscrutado?.def, b: e.votosBlancos?.def, n: e.votosNulos?.def, v: e.votosValidos?.def, t: e.votosTotales?.def, p: {} };
    for (const x of e.partidos || []) { const v = x.votos?.def; if (v) o.p[x.codigo] = [v, x.enfrentamiento ?? null]; }
    return o;
  }
  function compactAv(s, f23) { // [hora, % participación, % electores informados, % 2023 a la misma hora]
    const av = (s?.avances?.avances || []).map(a => [a.hora, P(a.participacion), P(a.porcentajeElectores),
      P((a.avancesAnt || []).find(b => b.convocatoria === '07-23')?.participacion) ?? null]);
    return { n: s?.nombre, cn: s?.censoNoche, f23, av };
  }
  function unit(s, withBase) {
    const o = { c: s.codigo, n: s.nombre, l: s.nivel, cn: s.censoNoche, nm: s.numMesas, k: s.escrutinio?.cargos ?? null, cera: s.isCera || null, e: compactEsc(s.escrutinio) };
    if (s.nivel <= 70) o.pl = (s.escrutinio?.partidos || []).map(x => x.codigo);
    if (withBase) o.a = compactAnt(s.escrutinioAnt || s.escrutinio?.escrutinioAnt);
    return o;
  }

  async function round(force) {
    if (st.busy || st.pausedUntil > Date.now()) return; st.busy = true; const t0 = Date.now();
    try {
      st.round++;
      const nom = st.nom || (st.nom = await get('/nomenclator/getNomenclator'));
      const congCircs = nom.amb.find(a => a.elec === 2).ambitos.filter(a => a.ic === 1);
      const senCircs = nom.amb.find(a => a.elec === 3).ambitos.filter(a => a.ic === 1);
      const withBase = !st.baseSent;
      const out = { __elec29n: 1, round: st.round, ts: new Date().toISOString(), withBase, cong: {}, sen: {}, nat: null };
      const nat = await get('/scope/data/getScopeData/00000000000000000000000b/1/2/1/1/30');
      out.nat = nat ? unit(nat.scope, withBase) : null;
      const provSumm = {}; for (const m of nat?.mapa || []) provSumm[m.codigo] = m.escrutinio?.envio + ':' + P(m.escrutinio?.censoNocheEscrutado);
      // avances de participación (14:00, 18:00) + participación final 2023 de residentes (pro): solo hasta tenerlos
      if (!st.avDone || withBase) {
        const avr = await get('/scope/data/getScopeData/00000000000000000000000b/1/2/0/1/30');
        if (avr) {
          const f23 = {}; for (const m of nat?.mapa || []) f23[m.codigo] = P(m.escrutinioAnt?.[0]?.participacion) ?? null;
          out.av = { nat: compactAv(avr.scope, P(nat?.scope?.escrutinioAnt?.[0]?.participacion) ?? null), prov: {} };
          for (const m of avr.mapa || []) out.av.prov[m.codigo] = compactAv(m, f23[m.codigo] ?? null);
          st.avDone = (out.av.nat.av || []).some(a => a[0] === '18:00' && (a[2] || 0) >= 95);
        }
      }
      let fetched = 0;
      for (const c of congCircs) {
        const key = provSumm[c.co];
        if (!force && !withBase && key !== undefined && st.lastEnv['C' + c.co] === key) continue; // sin cambios
        const d = await get(`/scope/data/getScopeData/${c.c}/1/2/1/1/90`);
        if (!d) continue;
        out.cong[c.co] = { prov: unit(d.scope, withBase), munis: (d.mapa || []).map(m => unit(m, withBase)) };
        st.lastEnv['C' + c.co] = key; fetched++;
        await sleep(400);
      }
      if (withBase || force || st.round % SEN_EVERY === 1) {
        for (const c of senCircs) {
          const d = await get(`/scope/data/getScopeData/${c.c}/2/3/1/0`);
          if (!d) continue;
          out.sen[c.co + '_' + c.l] = unit(d.scope, withBase);
          await sleep(300);
        }
      }
      const blob = new Blob([JSON.stringify(out)], { type: 'application/json' });
      await save(blob, `elec29n_r${String(st.round).padStart(4, '0')}.json`);
      if (withBase) st.baseSent = true;
      log(`ronda ${st.round}: ${fetched} provincias Congreso, ${Object.keys(out.sen).length} Senado, ${(blob.size / 1e6).toFixed(1)} MB, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
    } catch (e) {
      if (e instanceof Blocked) {
        st.pausedUntil = Date.now() + PAUSE_MS;
        log(`BLOQUEO: ${e.message}; pausa hasta ${new Date(st.pausedUntil).toLocaleTimeString()}`);
        setBtn(`⏸️ La web oficial ha pedido una pausa · reintento a las ${new Date(st.pausedUntil).toLocaleTimeString().slice(0, 5)}`, '#b45309');
      } else log('ERROR ' + e);
    } finally {
      st.busy = false;
      if (!(st.pausedUntil > Date.now()) && st.dir) setBtn('✅ Colector en marcha (cada 5 min) · NO cierres ni recargues esta pestaña', '#15803d');
    }
  }
  // Solo guardado directo en carpeta: sin carpeta elegida NO descarga nada (la ronda falla y se registra).
  async function save(blob, name) {
    if (!st.dir) throw new Error('sin carpeta elegida');
    const fh = await st.dir.getFileHandle(name, { create: true });
    const w = await fh.createWritable(); await w.write(blob); await w.close();
  }
  function setBtn(text, bg) { const b = document.getElementById('elec-dir-btn'); if (b) { b.textContent = text; b.style.background = bg; } }
  st.save = save;
  st.runRound = round;
  st.start = (ms = EVERY_MS) => { clearInterval(st.timer); st.timer = setInterval(() => round(false), ms); round(false); return 'loop cada ' + ms / 1000 + ' s'; };
  st.stop = () => { clearInterval(st.timer); return 'parado'; };
  // botón para elegir la carpeta (requiere un clic del usuario); si eligen raw, entra en raw\inbox
  if (!document.getElementById('elec-dir-btn')) {
    const b = document.createElement('button'); b.id = 'elec-dir-btn';
    b.textContent = '📁 Pulsa aquí y elige la carpeta: elecciones-29n › raw › inbox';
    b.style.cssText = 'position:fixed;z-index:99999;right:16px;bottom:16px;padding:14px 18px;font:600 16px system-ui;background:#1f5eff;color:#fff;border:0;border-radius:10px;box-shadow:0 4px 16px rgba(0,0,0,.3);cursor:pointer';
    b.onclick = async () => {
      try {
        let d = await window.showDirectoryPicker({ mode: 'readwrite', id: 'elec29n' });
        if (d.name !== 'inbox') d = await d.getDirectoryHandle('inbox', { create: true });
        st.dir = d; log('carpeta elegida: ' + d.name);
        setBtn('✅ Colector en marcha (cada 5 min) · NO cierres ni recargues esta pestaña', '#15803d');
        st.start();
      } catch (e) { log('carpeta no elegida: ' + e); }
    };
    document.body.appendChild(b);
  }
  return 'collector listo';
})();
