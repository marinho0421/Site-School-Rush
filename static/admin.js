(() => {
  const root = document.getElementById("admin-root");
  const H = { "X-Requested-With": "SchoolRush" };
  let C = null;
  let tab = "download";

  const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const imgUrl = (r) => !r ? "" : r.startsWith("static:") ? "/static/" + r.slice(7) : r.startsWith("media:") ? "/media/" + r.slice(6) : "";
  const size = (n) => { const u = ["B", "KB", "MB", "GB"]; let i = 0; while (n >= 1024 && i < 3) { n /= 1024; i++; } return (i ? n.toFixed(1) : n) + " " + u[i]; };

  async function api(path, body) {
    const r = await fetch(path, { method: "POST", headers: { ...H, "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || "Erro " + r.status);
    return j;
  }

  function upload(path, file, extra, onProgress) {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("POST", path);
      Object.entries({ ...H, "X-Filename": encodeURIComponent(file.name), ...extra }).forEach(([k, v]) => x.setRequestHeader(k, v));
      x.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded / e.total);
      x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch {} x.status < 300 ? resolve(j) : reject(new Error(j.error || "Erro " + x.status)); };
      x.onerror = () => reject(new Error("Falha de rede durante o envio"));
      x.send(file);
    });
  }

  async function load() {
    const r = await fetch("/api/admin/content");
    if (!r.ok) return location.reload();
    C = await r.json();
    render();
  }

  function say(msg, ok = true) {
    const s = document.getElementById("status");
    if (s) { s.textContent = msg; s.className = "status " + (ok ? "ok" : "err"); }
  }

  function render() {
    root.innerHTML = "";
    root.append(el(`<div class="admin-bar"><h1>Painel do dono</h1>
      <form method="post" action="/admin/logout"><button class="btn alt small-btn">Sair</button></form></div>`));
    const tabs = el(`<div class="admin-tabs"></div>`);
    [["download", "⬇ Download"], ["about", "Sobre o jogo"], ["devs", "Desenvolvedores"], ["site", "Site & senha"]].forEach(([k, label]) => {
      const b = el(`<button type="button" class="${tab === k ? "on" : ""}">${label}</button>`);
      b.onclick = () => { collect(); tab = k; render(); };
      tabs.append(b);
    });
    root.append(tabs);
    root.append(panelDownload(), panelAbout(), panelDevs(), panelSite());
    root.querySelectorAll(".panel").forEach((p) => p.classList.toggle("on", p.dataset.k === tab));
    const bar = el(`<div class="savebar"><button type="button" class="btn" id="save">💾 Salvar alterações</button><span id="status" class="status"></span></div>`);
    bar.querySelector("#save").onclick = save;
    root.append(bar);
  }

  // ---- painéis -----------------------------------------------------------
  function panelDownload() {
    const d = C.download;
    const p = el(`<div class="panel" data-k="download">
      <div class="box"><h3>Arquivos do jogo</h3>
        <ul class="filelist" id="files"></ul>
        <label>Rótulo do botão (ex.: Windows)<input type="text" id="up-label" placeholder="Windows (.zip)"></label>
        <label>Escolher arquivo do jogo (.zip, .exe, .rar…)<input type="file" id="up-file"></label>
        <div class="progress" id="prog"><div></div></div>
        <button type="button" class="btn" id="up-btn">⬆ Enviar arquivo</button>
        <p><small>O arquivo vai direto para o site e já aparece na aba Download. Arquivos grandes podem demorar: não feche a página até terminar.</small></p>
      </div>
      <div class="row"><label>Título da seção<input type="text" data-f="download.headline"></label>
        <label>Versão<input type="text" data-f="download.version"></label></div>
      <label>Descrição<textarea data-f="download.description"></textarea></label>
      <div class="row"><label>Novidades da versão<textarea data-f="download.notes"></textarea></label>
        <label>Requisitos (uma linha por item)<textarea data-f="download.requirements"></textarea></label></div>
    </div>`);
    const ul = p.querySelector("#files");
    if (!d.files.length) ul.append(el(`<li><span class="meta">Nenhum arquivo enviado ainda.</span></li>`));
    d.files.forEach((f) => {
      const li = el(`<li><span class="meta"><b>${esc(f.name)}</b><br>${size(f.size)} · enviado em ${esc(f.date)}</span>
        <input type="text" value="${esc(f.label)}" placeholder="Rótulo do botão" data-id="${esc(f.id)}">
        <a class="btn alt small-btn" href="/files/${esc(f.id)}">Testar</a>
        <button type="button" class="btn danger small-btn">Excluir</button></li>`);
      li.querySelector("button").onclick = async () => {
        if (!confirm("Excluir " + f.name + "? Quem tentar baixar não conseguirá mais.")) return;
        try { await api("/api/admin/delete-game", { id: f.id }); await load(); say("Arquivo excluído."); } catch (e) { say(e.message, false); }
      };
      ul.append(li);
    });
    p.querySelector("#up-btn").onclick = async () => {
      const file = p.querySelector("#up-file").files[0];
      if (!file) return say("Escolha um arquivo primeiro.", false);
      const prog = p.querySelector("#prog"), bar = prog.firstElementChild;
      prog.style.display = "block"; bar.style.width = "0";
      say("Enviando…");
      try {
        await upload("/api/admin/upload-game", file, { "X-Label": encodeURIComponent(p.querySelector("#up-label").value || file.name) },
          (r) => { bar.style.width = (r * 100).toFixed(1) + "%"; say("Enviando… " + (r * 100).toFixed(0) + "%"); });
        collect(); await save(true); await load(); say("✔ Arquivo enviado! Já está na aba Download.");
      } catch (e) { say(e.message, false); }
    };
    bindFields(p);
    return p;
  }

  function panelAbout() {
    const p = el(`<div class="panel" data-k="about">
      <label>Título<input type="text" data-f="about.game_title"></label>
      <label>Texto sobre o jogo (separe parágrafos com uma linha em branco)<textarea style="min-height:280px" data-f="about.game_text"></textarea></label>
      <label>Título dos personagens<input type="text" data-f="about.characters_title"></label>
      <label>Texto dos personagens<textarea style="min-height:200px" data-f="about.characters_text"></textarea></label>
      <label>Título da escolha de personagem<input type="text" data-f="about.choice_title"></label>
      <label>Texto sobre a escolha do jogador (João ou Emília)<textarea data-f="about.choice_text"></textarea></label>
      <div class="box"><h3>Personagens (lado esquerdo e direito)</h3><div id="chars"></div></div>
    </div>`);
    const wrap = p.querySelector("#chars");
    [["joao", "Esquerda"], ["emilia", "Direita"]].forEach(([k, side]) => {
      const row = el(`<div class="row" style="align-items:end;margin-bottom:14px">
        <label>${side}: nome<input type="text" data-f="about.${k}_name"></label>
        <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
          <img class="thumb" style="height:96px;width:auto" src="${esc(imgUrl(C.about[k + "_image"]))}" alt="">
          <input type="file" accept="image/*" style="max-width:220px"><button type="button" class="btn alt small-btn">Trocar imagem</button></div></div>`);
      row.querySelector("button").onclick = async () => {
        const f = row.querySelector("input[type=file]").files[0];
        if (!f) return say("Escolha uma imagem.", false);
        try { collect(); const r = await upload("/api/admin/upload-image", f, {}); C.about[k + "_image"] = r.src; render(); say("Imagem trocada. Lembre de salvar."); }
        catch (e) { say(e.message, false); }
      };
      wrap.append(row);
    });
    bindFields(p);
    return p;
  }

  function panelDevs() {
    const p = el(`<div class="panel" data-k="devs"><label>Frase de introdução<input type="text" data-f="devs.intro"></label><div id="dl"></div>
      <button type="button" class="btn alt" id="dev-add">+ Adicionar desenvolvedor</button></div>`);
    const dl = p.querySelector("#dl");
    C.devs.list.forEach((d, i) => {
      const box = el(`<div class="box"><h3>Desenvolvedor ${i + 1}</h3>
        <div class="row"><label>Nome<input type="text" data-d="${i}.name" value="${esc(d.name)}"></label>
        <label>Função<input type="text" data-d="${i}.role" value="${esc(d.role)}"></label></div>
        <label>Sobre<textarea data-d="${i}.bio">${esc(d.bio)}</textarea></label>
        <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap">
          ${d.photo ? `<img class="thumb" src="${esc(imgUrl(d.photo))}" alt="">` : ""}
          <input type="file" accept="image/*" style="max-width:260px"><button type="button" class="btn alt small-btn" data-up>Enviar foto</button>
          <button type="button" class="btn danger small-btn" data-del>Remover pessoa</button></div></div>`);
      box.querySelector("[data-up]").onclick = async () => {
        const f = box.querySelector("input[type=file]").files[0];
        if (!f) return say("Escolha uma foto.", false);
        try { collect(); const r = await upload("/api/admin/upload-image", f, {}); C.devs.list[i].photo = r.src; render(); say("Foto enviada. Lembre de salvar."); }
        catch (e) { say(e.message, false); }
      };
      box.querySelector("[data-del]").onclick = () => { if (confirm("Remover " + (d.name || "esta pessoa") + "?")) { collect(); C.devs.list.splice(i, 1); render(); } };
      dl.append(box);
    });
    p.querySelector("#dev-add").onclick = () => { collect(); C.devs.list.push({ name: "", role: "", bio: "", photo: "" }); render(); };
    bindFields(p);
    return p;
  }

  function panelSite() {
    const p = el(`<div class="panel" data-k="site">
      <div class="row"><label>Nome do jogo<input type="text" data-f="site.title"></label>
      <label>Frase de destaque<input type="text" data-f="site.tagline"></label></div>
      <div class="box"><h3>Trocar senha</h3>
        <div class="row"><label>Senha atual<input type="password" id="pw-cur" autocomplete="current-password"></label>
        <label>Nova senha (mín. 8)<input type="password" id="pw-new" autocomplete="new-password"></label></div>
        <button type="button" class="btn alt" id="pw-btn">Trocar senha</button></div></div>`);
    p.querySelector("#pw-btn").onclick = async () => {
      try { await api("/api/admin/password", { current: p.querySelector("#pw-cur").value, new: p.querySelector("#pw-new").value }); say("Senha alterada."); p.querySelector("#pw-cur").value = p.querySelector("#pw-new").value = ""; }
      catch (e) { say(e.message, false); }
    };
    bindFields(p);
    return p;
  }

  // ---- ligação campo <-> objeto ------------------------------------------
  function bindFields(scope) {
    scope.querySelectorAll("[data-f]").forEach((inp) => {
      const [s, k] = inp.dataset.f.split(".");
      inp.value = C[s][k] ?? "";
    });
  }

  function collect() {
    if (!C) return;
    root.querySelectorAll("[data-f]").forEach((inp) => { const [s, k] = inp.dataset.f.split("."); C[s][k] = inp.value; });
    root.querySelectorAll("[data-d]").forEach((inp) => { const [i, k] = inp.dataset.d.split("."); C.devs.list[i][k] = inp.value; });
    root.querySelectorAll("[data-ci]").forEach((inp) => { C.about.character_images[inp.dataset.ci].caption = inp.value; });
    root.querySelectorAll("[data-id]").forEach((inp) => { const f = C.download.files.find((x) => x.id === inp.dataset.id); if (f) f.label = inp.value; });
  }

  async function save(quiet) {
    collect();
    try { await api("/api/admin/content", C); if (quiet !== true) say("✔ Salvo! O site já está atualizado."); }
    catch (e) { say(e.message, false); }
  }

  load();
})();
