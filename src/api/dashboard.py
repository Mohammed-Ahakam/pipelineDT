"""Interface ShopPulse : supervision du pipeline et indicateurs Gold.

Page autonome (HTML/CSS/JS embarqués, aucun CDN, aucune image externe,
icônes SVG inline, police système). Menu latéral et cinq vues navigables
par hash : Vue d'ensemble, Qualité, Opérations, Journal, Fonctionnalités.
Toutes les valeurs affichées viennent des endpoints existants :
GET /api/v1/pipeline/status, GET /api/v1/analytics/* et
POST /api/v1/pipeline/run.
"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ShopPulse — Pipeline e-commerce</title>
<style>
  :root{
    --bg:#F5F4FD; --card:#FFFFFF; --ink:#0E1033; --muted:#4B4F75;
    --accent:#4F35D9; --accent-soft:#ECE8FC; --line:#E4E2F4;
    --green:#159A5C; --green-soft:#E1F4EA;
    --blue:#2B6FE0; --blue-soft:#E3EDFC;
    --orange:#E07B1F; --orange-soft:#FCEEDD;
    --grey:#7A7FA3; --grey-soft:#ECECF3;
    --red:#D93A3A; --red-soft:#FCE7E7;
    --radius:18px; --shadow:0 6px 24px rgba(14,16,51,.07);
  }
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
       background:var(--bg);color:var(--ink);line-height:1.45}
  a{color:var(--accent)}
  svg{display:block}

  /* ---------- Menu latéral ---------- */
  .sidebar{position:fixed;inset:0 auto 0 0;width:240px;background:#0E1033;color:#fff;
           padding:26px 18px;display:flex;flex-direction:column;overflow:hidden;z-index:10}
  .logo{display:flex;align-items:center;gap:12px;padding:2px 8px 26px;position:relative;z-index:1}
  .logo-mark{width:42px;height:42px;border-radius:12px;background:var(--accent);
             display:flex;align-items:center;justify-content:center;flex:none}
  .logo-name{font-size:21px;font-weight:800;letter-spacing:.2px}
  .logo-sub{font-size:11.5px;color:#B4B7D6;margin-top:1px}
  nav{display:flex;flex-direction:column;gap:6px;position:relative;z-index:1}
  nav a{display:flex;align-items:center;gap:12px;padding:11px 14px;border-radius:12px;
        color:#B4B7D6;text-decoration:none;font-size:14.5px;font-weight:600;transition:.15s}
  nav a svg{flex:none}
  nav a:hover{color:#fff;background:rgba(255,255,255,.07)}
  nav a.active{background:var(--accent);color:#fff;box-shadow:0 8px 18px rgba(79,53,217,.45)}
  .sidebar-foot{margin-top:auto;position:relative;z-index:1;color:#B4B7D6;font-size:12px;
                padding:0 8px;line-height:1.5}
  .sidebar-curve{position:absolute;left:-70px;bottom:-110px;width:300px;height:300px;
                 border-radius:50%;background:rgba(79,53,217,.35);pointer-events:none}
  .sidebar-curve::after{content:"";position:absolute;left:60px;top:-40px;width:220px;height:220px;
                 border-radius:50%;background:rgba(79,53,217,.22)}

  /* ---------- Contenu ---------- */
  main{margin-left:240px;padding:30px 34px 40px;max-width:1380px}
  .view{display:none}
  .view.active{display:block;animation:fade .18s ease}
  @keyframes fade{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
  .page-head{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start;
             justify-content:space-between;margin-bottom:22px}
  h1{font-size:28px;font-weight:800;letter-spacing:-.3px}
  .subtitle{color:var(--muted);font-size:14px;margin-top:4px;max-width:640px}
  h2{font-size:16.5px;font-weight:750;margin-bottom:4px}
  .card-sub{color:var(--muted);font-size:13px;margin-bottom:14px}
  .head-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  .badge{padding:8px 14px;border-radius:999px;font-weight:700;font-size:13px;
         background:var(--grey-soft);color:var(--muted)}
  .badge.pass{background:var(--green-soft);color:var(--green)}
  .badge.fail{background:var(--red-soft);color:var(--red)}
  button{font-family:inherit;border:0;cursor:pointer;font-weight:700;font-size:14px;
         border-radius:12px;padding:11px 18px;display:inline-flex;align-items:center;gap:9px;
         transition:.15s}
  button:disabled{opacity:.55;cursor:wait}
  .btn-primary{background:var(--accent);color:#fff;box-shadow:0 8px 18px rgba(79,53,217,.32)}
  .btn-primary:hover:not(:disabled){background:#4029B8}
  .btn-ghost{background:#fff;color:var(--ink);border:1px solid var(--line)}
  .btn-ghost:hover{border-color:var(--accent);color:var(--accent)}
  .card{background:var(--card);border-radius:var(--radius);box-shadow:var(--shadow);
        padding:22px;margin-bottom:18px}
  .state-banner{display:none;border-radius:14px;padding:13px 18px;font-size:14px;
                font-weight:600;margin-bottom:18px}
  .state-banner.show{display:block}
  .state-banner.loading{background:var(--accent-soft);color:var(--accent)}
  .state-banner.error{background:var(--red-soft);color:var(--red)}
  .empty{color:var(--muted);font-size:14px;padding:16px 4px;text-align:center}

  /* ---------- KPI ---------- */
  .kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:18px}
  .kpi{background:var(--card);border-radius:var(--radius);box-shadow:var(--shadow);padding:20px}
  .kpi-top{display:flex;align-items:center;gap:12px;margin-bottom:12px}
  .kpi-icon{width:44px;height:44px;border-radius:13px;display:flex;align-items:center;
            justify-content:center;flex:none}
  .kpi-icon.violet{background:var(--accent-soft);color:var(--accent)}
  .kpi-icon.blue{background:var(--blue-soft);color:var(--blue)}
  .kpi-icon.green{background:var(--green-soft);color:var(--green)}
  .kpi-icon.orange{background:var(--orange-soft);color:var(--orange)}
  .kpi .label{color:var(--muted);font-size:13px;font-weight:600}
  .kpi .value{font-size:29px;font-weight:800;letter-spacing:-.4px;line-height:1.15}
  .kpi .note{color:var(--muted);font-size:12.5px;margin-top:4px}
  .spark{margin-top:10px;width:100%;height:38px}

  /* ---------- Parcours ---------- */
  .flow{display:grid;grid-template-columns:repeat(5,1fr);gap:14px}
  .step{position:relative;padding:16px 6px 2px}
  .step-bar{height:6px;border-radius:999px;margin-bottom:14px}
  .step:not(:last-child)::after{content:"";position:absolute;right:-13px;top:34px;
        width:9px;height:9px;border-top:2.5px solid #C6C3E4;border-right:2.5px solid #C6C3E4;
        transform:rotate(45deg)}
  .step .name{font-weight:800;font-size:13px;text-transform:uppercase;letter-spacing:.7px}
  .step .value{font-size:23px;font-weight:800;margin:5px 0 2px}
  .step .detail{color:var(--muted);font-size:12.5px}

  /* ---------- Graphiques ---------- */
  .grid2{display:grid;grid-template-columns:1.25fr 1fr;gap:18px}
  .grid2 .card{margin-bottom:18px}
  .daily{display:flex;align-items:flex-end;gap:3px;height:170px;margin-top:8px;
         border-bottom:2px solid var(--line);padding-top:10px}
  .daily .col{flex:1;background:linear-gradient(180deg,#7B63E8,var(--accent));
              border-radius:5px 5px 0 0;min-height:3px;transition:.15s}
  .daily .col:hover{background:var(--ink)}
  .axis{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;margin-top:8px}
  .cat-row{display:grid;grid-template-columns:38px 1fr auto;gap:12px;align-items:center;
           padding:9px 0;border-bottom:1px solid var(--line)}
  .cat-row:last-child{border-bottom:0}
  .cat-icon{width:38px;height:38px;border-radius:11px;display:flex;align-items:center;
            justify-content:center}
  .cat-name{font-weight:700;font-size:14px;text-transform:capitalize}
  .cat-track{background:var(--grey-soft);border-radius:999px;height:8px;overflow:hidden;margin-top:6px}
  .cat-fill{height:100%;border-radius:999px;min-width:2px}
  .cat-amount{text-align:right}
  .cat-amount b{font-size:15px}
  .cat-amount span{display:block;color:var(--muted);font-size:12.5px;font-weight:600}
  .bar-row{display:grid;grid-template-columns:150px 1fr 110px;gap:12px;align-items:center;
           font-size:13.5px;padding:6px 0}
  .bar-track{background:var(--grey-soft);border-radius:999px;height:14px;overflow:hidden}
  .bar-fill{height:100%;background:var(--green);border-radius:999px;min-width:2px}
  .bar-val{text-align:right;font-weight:700}
  .bar-val span{color:var(--muted);font-weight:600;font-size:12px}

  /* ---------- Tableaux, puces, opérations ---------- */
  table{width:100%;border-collapse:collapse;font-size:14px}
  th,td{padding:10px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
  th{color:var(--muted);font-weight:650;font-size:12.5px;text-transform:uppercase;letter-spacing:.5px}
  td.num,th.num{text-align:right}
  .pill{display:inline-block;padding:3px 11px;border-radius:999px;font-size:12px;font-weight:800}
  .pill.pass{background:var(--green-soft);color:var(--green)}
  .pill.fail{background:var(--red-soft);color:var(--red)}
  .pill.info{background:var(--blue-soft);color:var(--blue)}
  .pill.warning{background:var(--orange-soft);color:var(--orange)}
  .pill.error{background:var(--red-soft);color:var(--red)}
  .reason-row{display:flex;justify-content:space-between;gap:14px;font-size:13.5px;
              padding:8px 0;border-bottom:1px solid var(--line)}
  .reason-row:last-child{border-bottom:0}
  .chips{display:flex;flex-wrap:wrap;gap:9px;margin:10px 0}
  .chip{border-radius:999px;padding:7px 15px;font-size:13.5px;font-weight:700;
        background:var(--grey-soft);color:var(--muted);text-transform:capitalize}
  .chip.done{background:var(--green-soft);color:var(--green)}
  .ops{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
  .ops .card{margin-bottom:0}
  .ops .value{font-size:26px;font-weight:800;margin:6px 0 3px}
  .ops .label{color:var(--muted);font-size:13px;font-weight:600}
  .ops .note{color:var(--muted);font-size:12.5px;margin-top:3px}

  /* ---------- Journal ---------- */
  .filters{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px}
  .filter-btn{background:#fff;border:1px solid var(--line);color:var(--muted);
              padding:8px 16px;border-radius:999px;font-size:13px}
  .filter-btn.active{background:var(--accent);border-color:var(--accent);color:#fff}
  .log-table td{font-size:13px}
  .log-time{color:var(--muted);white-space:nowrap;font-variant-numeric:tabular-nums}
  .log-msg{word-break:break-word}

  /* ---------- Fonctionnalités ---------- */
  .features{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
  .feature{background:var(--card);border-radius:var(--radius);box-shadow:var(--shadow);
           padding:20px;display:flex;flex-direction:column;gap:10px}
  .feature-head{display:flex;align-items:center;gap:11px}
  .feature-icon{width:40px;height:40px;border-radius:12px;background:var(--accent-soft);
                color:var(--accent);display:flex;align-items:center;justify-content:center;flex:none}
  .feature b{font-size:15px}
  .feature p{color:var(--muted);font-size:13px;flex:1}
  .cmd{display:flex;align-items:center;gap:8px;background:#0E1033;border-radius:12px;
       padding:10px 12px}
  .cmd code{flex:1;color:#D9D5FA;font-size:11.5px;word-break:break-all;
            font-family:ui-monospace,Consolas,monospace}
  .copy-btn{background:rgba(255,255,255,.12);color:#fff;padding:7px 11px;border-radius:9px;
            font-size:12px;flex:none}
  .copy-btn:hover{background:var(--accent)}
  footer{color:var(--muted);font-size:13px;margin-top:8px}

  @media(max-width:1100px){
    .kpis{grid-template-columns:repeat(2,1fr)}
    .features{grid-template-columns:repeat(2,1fr)}
    .grid2{grid-template-columns:1fr}
    .flow{grid-template-columns:repeat(3,1fr)}
    .step::after{display:none}
    .ops{grid-template-columns:1fr}
  }
  @media(max-width:860px){
    .sidebar{position:static;width:auto;padding:16px}
    .sidebar-curve,.sidebar-foot{display:none}
    .logo{padding-bottom:14px}
    nav{flex-direction:row;overflow-x:auto;padding-bottom:4px}
    nav a{white-space:nowrap}
    main{margin-left:0;padding:22px 16px 34px}
  }
  @media(max-width:560px){
    .kpis,.features,.flow{grid-template-columns:1fr}
    .bar-row{grid-template-columns:105px 1fr 84px}
    h1{font-size:24px}
    .log-time{display:none}
  }
</style>
</head>
<body>

<aside class="sidebar">
  <div class="logo">
    <div class="logo-mark" aria-hidden="true">
      <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2"
           stroke-linecap="round" stroke-linejoin="round">
        <path d="M5 8h14l-1.2 11a2 2 0 0 1-2 1.8H8.2a2 2 0 0 1-2-1.8L5 8Z"/>
        <path d="M8.5 10V6.5a3.5 3.5 0 0 1 7 0V10"/>
      </svg>
    </div>
    <div>
      <div class="logo-name">ShopPulse</div>
      <div class="logo-sub">Pipeline e-commerce</div>
    </div>
  </div>
  <nav id="main-nav" aria-label="Navigation principale">
    <a href="#vue-ensemble" data-view="overview">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/></svg>
      Vue d’ensemble</a>
    <a href="#qualite" data-view="quality">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 2.6V11c0 4.6-3 8.4-7 10-4-1.6-7-5.4-7-10V5.6L12 3Z"/><path d="m9 11.6 2.1 2.1L15.4 9.4"/></svg>
      Qualité</a>
    <a href="#operations" data-view="operations">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/></svg>
      Opérations</a>
    <a href="#journal" data-view="journal">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h9l4 4v14H6z"/><path d="M14.5 3v4.5H19M9 12h6M9 16h6"/></svg>
      Journal</a>
    <a href="#fonctionnalites" data-view="features">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m8 7-4.5 5L8 17M16 7l4.5 5L16 17"/></svg>
      Fonctionnalités</a>
  </nav>
  <div class="sidebar-foot">Architecture Medallion<br>Bronze · Silver · Gold<br>
    Données simulées, anomalies contrôlées.</div>
  <div class="sidebar-curve" aria-hidden="true"></div>
</aside>

<main>
  <div id="state-banner" class="state-banner" role="status"></div>

  <!-- ================= Vue d’ensemble ================= -->
  <section class="view" id="view-overview">
    <div class="page-head">
      <div>
        <h1>Vue d’ensemble</h1>
        <p class="subtitle">Supervision du pipeline ShopPulse : parcours des données,
          indicateurs Gold et décision de la porte qualité.</p>
      </div>
      <div class="head-actions">
        <span id="gate-badge" class="badge">Porte qualité : …</span>
        <button class="btn-ghost" type="button" onclick="loadAll()">Actualiser</button>
        <button id="run-btn" class="btn-primary" type="button" onclick="runPipeline()">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4.8v14.4c0 .9 1 1.5 1.8 1L20 13a1.15 1.15 0 0 0 0-2L8.8 3.8C8 3.3 7 3.9 7 4.8Z"/></svg>
          <span id="run-btn-label">Exécuter le pipeline</span>
        </button>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi">
        <div class="kpi-top">
          <div class="kpi-icon violet"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18.5 5.5A8 8 0 1 0 18.5 18.5M4 10h9M4 14h8"/></svg></div>
          <div class="label">Chiffre d’affaires simulé</div>
        </div>
        <div class="value" id="kpi-revenue">--</div>
        <svg class="spark" id="revenue-spark" viewBox="0 0 220 38" preserveAspectRatio="none"
             aria-hidden="true"></svg>
        <div class="note">Commandes validées en Gold uniquement</div>
      </div>
      <div class="kpi">
        <div class="kpi-top">
          <div class="kpi-icon blue"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4h2.4l2.2 12.2a1.8 1.8 0 0 0 1.8 1.4h8.9a1.8 1.8 0 0 0 1.8-1.4L21.5 8H6"/><circle cx="10" cy="21" r="1.3"/><circle cx="18" cy="21" r="1.3"/></svg></div>
          <div class="label">Commandes validées</div>
        </div>
        <div class="value" id="kpi-orders">--</div>
        <div class="note" id="kpi-orders-note">Table fact_orders</div>
      </div>
      <div class="kpi">
        <div class="kpi-top">
          <div class="kpi-icon green"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 2.6V11c0 4.6-3 8.4-7 10-4-1.6-7-5.4-7-10V5.6L12 3Z"/><path d="m9 11.6 2.1 2.1L15.4 9.4"/></svg></div>
          <div class="label">Score qualité</div>
        </div>
        <div class="value" id="kpi-quality">--</div>
        <div class="note">Seuil de publication : 80 / 100</div>
      </div>
      <div class="kpi">
        <div class="kpi-top">
          <div class="kpi-icon orange"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4 2.8 20h18.4L12 4Z"/><path d="M12 10v4.4M12 17.4v.2"/></svg></div>
          <div class="label">Taux de quarantaine</div>
        </div>
        <div class="value" id="kpi-quarantine">--</div>
        <div class="note">Enregistrements rejetés avec motif</div>
      </div>
    </div>

    <div class="card">
      <h2>Parcours des données</h2>
      <p class="card-sub">De la zone d’arrivée découplée à l’entrepôt Gold.</p>
      <div class="flow" id="flow"><div class="empty">Chargement…</div></div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>Ventes par jour</h2>
        <p class="card-sub">Chiffre d’affaires quotidien des commandes validées.</p>
        <div class="daily" id="daily-chart"><div class="empty">Chargement…</div></div>
        <div class="axis"><span id="daily-first"></span><span id="daily-mid"></span>
          <span id="daily-last"></span></div>
      </div>
      <div class="card">
        <h2>Chiffre d’affaires par catégorie</h2>
        <p class="card-sub">Part de chaque catégorie dans le total validé.</p>
        <div id="category-bars"><div class="empty">Chargement…</div></div>
      </div>
    </div>
  </section>

  <!-- ================= Qualité ================= -->
  <section class="view" id="view-quality">
    <div class="page-head">
      <div>
        <h1>Qualité</h1>
        <p class="subtitle">Audit par domaine, motifs de quarantaine et parcours des visiteurs.</p>
      </div>
      <span id="gate-badge-quality" class="badge">Porte qualité : …</span>
    </div>
    <div class="card">
      <h2>Audit qualité par domaine</h2>
      <p class="card-sub">Enregistrements valides et mis en quarantaine par la couche Silver.</p>
      <table>
        <thead><tr><th>Domaine</th><th class="num">Valides</th><th class="num">Quarantaine</th>
          <th class="num">Taux</th><th>Statut</th></tr></thead>
        <tbody id="quality-rows"><tr><td colspan="5" class="empty">Chargement…</td></tr></tbody>
      </table>
    </div>
    <div class="grid2">
      <div class="card">
        <h2>Motifs de quarantaine</h2>
        <p class="card-sub">Raisons de rejet les plus fréquentes, avec leur motif.</p>
        <div id="quarantine-reasons"><div class="empty">Chargement…</div></div>
      </div>
      <div class="card">
        <h2>Parcours des visiteurs</h2>
        <p class="card-sub">Événements de navigation validés, par type.</p>
        <div id="funnel-bars"><div class="empty">Chargement…</div></div>
      </div>
    </div>
  </section>

  <!-- ================= Opérations ================= -->
  <section class="view" id="view-operations">
    <div class="page-head">
      <div>
        <h1>Opérations</h1>
        <p class="subtitle">Reprise après panne, chemin ELT, streaming et fichiers en arrivée.</p>
      </div>
    </div>
    <div class="card">
      <h2>Point de contrôle — reprise après panne</h2>
      <p class="card-sub">Étapes terminées et mémorisées ; la reprise repart de la première
        étape non terminée.</p>
      <div class="chips" id="checkpoint-chips"><span class="empty">Chargement…</span></div>
      <div class="empty" id="checkpoint-note" style="text-align:left;padding:4px 0"></div>
    </div>
    <div class="ops">
      <div class="card">
        <div class="label">Chemin ELT (staging SQL)</div>
        <div class="value" id="ops-elt">--</div>
        <div class="note" id="ops-elt-note">Lancer : run-elt</div>
      </div>
      <div class="card">
        <div class="label">Streaming (événements dans le flux)</div>
        <div class="value" id="ops-stream">--</div>
        <div class="note" id="ops-stream-note">Lancer : stream --events 20</div>
      </div>
      <div class="card">
        <div class="label">Fichiers en zone d’arrivée</div>
        <div class="value" id="ops-incoming">--</div>
        <div class="note" id="ops-incoming-note">CSV, JSON et fichier plat JSONL</div>
      </div>
    </div>
  </section>

  <!-- ================= Journal ================= -->
  <section class="view" id="view-journal">
    <div class="page-head">
      <div>
        <h1>Journal du pipeline</h1>
        <p class="subtitle">Dernières lignes de <code>logs/pipeline.log</code> : exécutions,
          succès, erreurs et reprises.</p>
      </div>
    </div>
    <div class="card">
      <div class="filters" id="log-filters" role="group" aria-label="Filtrer par niveau">
        <button type="button" class="filter-btn active" data-level="ALL">Tous</button>
        <button type="button" class="filter-btn" data-level="INFO">INFO</button>
        <button type="button" class="filter-btn" data-level="WARNING">WARNING</button>
        <button type="button" class="filter-btn" data-level="ERROR">ERROR</button>
      </div>
      <table class="log-table">
        <thead><tr><th>Heure</th><th>Niveau</th><th>Message</th></tr></thead>
        <tbody id="logs"><tr><td colspan="3" class="empty">Chargement…</td></tr></tbody>
      </table>
    </div>
  </section>

  <!-- ================= Fonctionnalités ================= -->
  <section class="view" id="view-features">
    <div class="page-head">
      <div>
        <h1>Fonctionnalités du cahier des charges</h1>
        <p class="subtitle">Chaque fonctionnalité demandée, et la commande qui la démontre.</p>
      </div>
    </div>
    <div class="features" id="features"></div>
  </section>

  <footer>ShopPulse — données simulées avec anomalies contrôlées, pour démontrer le nettoyage,
    la quarantaine et le contrôle qualité. Documentation API : <a href="/docs">/docs</a></footer>
</main>

<script>
const fmt = n => Number(n || 0).toLocaleString('fr-FR', {maximumFractionDigits: 2});
const fmtEUR = n => Number(n || 0).toLocaleString('fr-FR',
  {style: 'currency', currency: 'EUR', maximumFractionDigits: 2});
const esc = s => String(s ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const PALETTE = ['#4F35D9', '#2B6FE0', '#159A5C', '#E07B1F', '#7A7FA3', '#B03A8C', '#0E7C86'];

const FEATURES = [
  ['Traitement batch', 'Traitement par lots des fichiers déposés dans la zone d’arrivée.',
   'python -m src.orchestration.cli generate --orders 600 --events 1800'],
  ['Streaming simulé', 'Producteur événement par événement et consommateur incrémental avec offset ; les événements valides rejoignent Bronze, Silver puis Gold.',
   'python -m src.orchestration.cli stream --events 20'],
  ['Découplage CSV + fichier plat', 'Zone d’arrivée découplée : CSV de commandes et fichier plat JSONL d’événements.',
   'python -m src.orchestration.cli run'],
  ['Contrats entre tâches', 'Schémas versionnés vérifiés avant Silver ; une colonne obligatoire manquante bloque avec un message explicite.',
   'python -m src.orchestration.cli contracts'],
  ['Idempotence', 'Relancer le pipeline ne crée aucun doublon : comptages inchangés.',
   'python -m src.orchestration.cli run'],
  ['Panne et reprise', 'Panne simulée à une étape, puis reprise depuis le point de contrôle.',
   'python -m src.orchestration.cli run --fail-at silver --retries 0'],
  ['Reprise depuis le checkpoint', 'Les étapes terminées sont sautées, seule la suite est réexécutée.',
   'python -m src.orchestration.cli run --resume'],
  ['ETL et ELT', 'ETL Python Silver vers Gold, et ELT par staging brut puis transformation SQL.',
   'python -m src.orchestration.cli run-elt'],
  ['Ingestion API', 'Réception de commandes par POST et récupération active par GET.',
   'python -m src.orchestration.cli ingest-api'],
  ['Ingestion SQL', 'Extraction incrémentale depuis une base SQL source, par dernier identifiant.',
   'python -m src.orchestration.cli ingest-sql --init'],
  ['UPSERT', 'Insertion ou mise à jour du même identifiant, sans doublon.',
   'python -m src.orchestration.cli demo-upsert'],
  ['Journalisation', 'Trace structurée de chaque étape, tentative, erreur et reprise.',
   'logs/pipeline.log'],
  ['Planification en arrière-plan', 'Exécution automatique et périodique du pipeline.',
   'python -m src.orchestration.cli watch --interval 30'],
  ['Retry et timeout', 'Nouvelles tentatives après échec ; timeout qui termine réellement le processus à la limite.',
   'python -m src.orchestration.cli demo-reliability'],
  ['Backfill', 'Retraitement des commandes d’une période de dates, de façon idempotente.',
   'python -m src.orchestration.cli backfill --from 2026-12-20 --to 2026-12-22'],
];
const FEATURE_ICON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" ' +
  'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="m8 7-4.5 5L8 17M16 7l4.5 5L16 17"/></svg>';
document.getElementById('features').innerHTML = FEATURES.map(([name, desc, cmd]) => `
  <article class="feature">
    <div class="feature-head"><div class="feature-icon">${FEATURE_ICON}</div><b>${esc(name)}</b></div>
    <p>${esc(desc)}</p>
    <div class="cmd"><code>${esc(cmd)}</code>
      <button type="button" class="copy-btn" data-cmd="${esc(cmd)}">Copier</button></div>
  </article>`).join('');
document.querySelectorAll('.copy-btn').forEach(btn => {
  btn.addEventListener('click', async () => {
    const text = btn.getAttribute('data-cmd');
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; document.body.appendChild(ta);
      ta.select(); document.execCommand('copy'); ta.remove();
    }
    const old = btn.textContent;
    btn.textContent = 'Copié ✓';
    setTimeout(() => { btn.textContent = old; }, 1600);
  });
});

/* ---------- Navigation par hash : une seule vue visible ---------- */
const ROUTES = {'#vue-ensemble': 'overview', '#qualite': 'quality',
                '#operations': 'operations', '#journal': 'journal',
                '#fonctionnalites': 'features'};
function showView() {
  const view = ROUTES[location.hash] || 'overview';
  document.querySelectorAll('.view').forEach(el =>
    el.classList.toggle('active', el.id === 'view-' + view));
  document.querySelectorAll('#main-nav a').forEach(el =>
    el.classList.toggle('active', el.getAttribute('data-view') === view));
}
window.addEventListener('hashchange', showView);
showView();

/* ---------- Journal : filtre par niveau ---------- */
let LOG_LINES = [];
let LOG_FILTER = 'ALL';
function parseLog(line) {
  const parts = String(line).split(' | ');
  if (parts.length >= 4) {
    return {time: parts[0].slice(11, 19), level: parts[1].trim(),
            message: parts.slice(3).join(' | ')};
  }
  return {time: '', level: 'INFO', message: String(line)};
}
function renderLogs() {
  const rows = LOG_LINES.map(parseLog)
    .filter(r => LOG_FILTER === 'ALL' || r.level === LOG_FILTER);
  document.getElementById('logs').innerHTML = rows.length ? rows.map(r => `
    <tr><td class="log-time">${esc(r.time)}</td>
      <td><span class="pill ${esc(r.level.toLowerCase())}">${esc(r.level)}</span></td>
      <td class="log-msg">${esc(r.message)}</td></tr>`).join('')
    : '<tr><td colspan="3" class="empty">Aucune ligne de journal pour ce niveau.</td></tr>';
}
document.querySelectorAll('#log-filters .filter-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    LOG_FILTER = btn.getAttribute('data-level');
    document.querySelectorAll('#log-filters .filter-btn').forEach(b =>
      b.classList.toggle('active', b === btn));
    renderLogs();
  });
});

function setBanner(kind, text) {
  const banner = document.getElementById('state-banner');
  banner.className = 'state-banner' + (kind ? ' show ' + kind : '');
  banner.textContent = text || '';
}
async function fetchJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(url + ' → HTTP ' + response.status);
  return response.json();
}
function sparkline(el, values) {
  if (!values.length) { el.innerHTML = ''; return; }
  const w = 220, h = 38, pad = 3;
  const max = Math.max(...values), min = Math.min(...values);
  const span = (max - min) || 1;
  const pts = values.map((v, i) => [
    pad + i * (w - 2 * pad) / Math.max(1, values.length - 1),
    h - pad - (v - min) / span * (h - 2 * pad)]);
  const line = pts.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  el.innerHTML =
    '<polygon points="' + pad + ',' + h + ' ' + line + ' ' + (w - pad) + ',' + h +
    '" fill="rgba(79,53,217,.14)"></polygon>' +
    '<polyline points="' + line + '" fill="none" stroke="#4F35D9" stroke-width="2.4" ' +
    'stroke-linejoin="round" stroke-linecap="round"></polyline>';
}
function funnelBars(el, rows) {
  const total = rows.reduce((sum, r) => sum + r.value, 0);
  const max = Math.max(1, ...rows.map(r => r.value));
  el.innerHTML = rows.length ? rows.map(r => `
    <div class="bar-row"><span>${esc(r.label)}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.max(1, r.value / max * 100)}%"></div></div>
      <span class="bar-val">${fmt(r.value)} <span>(${total ? (r.value / total * 100).toFixed(1) : '0'} %)</span></span>
    </div>`).join('')
    : '<div class="empty">Aucun événement : exécuter le pipeline.</div>';
}
const TAG_ICON = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
  'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="M3.5 12.5v-9h9L21 12l-8.5 8.5L3.5 12.5Z"/><circle cx="8" cy="8" r="1.6"/></svg>';

async function loadAll() {
  setBanner('loading', 'Chargement des données du pipeline…');
  try {
    const [status, daily, categories, funnel] = await Promise.all([
      fetchJSON('/api/v1/pipeline/status'),
      fetchJSON('/api/v1/analytics/daily-sales'),
      fetchJSON('/api/v1/analytics/category-performance'),
      fetchJSON('/api/v1/analytics/web-funnel'),
    ]);
    const q = status.quality || {};
    const gateText = 'Porte qualité : ' + (q.pipeline_gate || '—') +
      (q.overall_quality_score != null ? ' · score ' + q.overall_quality_score : '');
    ['gate-badge', 'gate-badge-quality'].forEach(id => {
      const badge = document.getElementById(id);
      badge.textContent = gateText;
      badge.className = 'badge ' + (q.pipeline_gate === 'PASSED' ? 'pass' : 'fail');
    });

    const steps = [
      ['Incoming', fmt(status.incoming.files) + ' fichiers',
       'Zone découplée CSV / JSON / JSONL', '#7A7FA3'],
      ['Bronze', fmt(status.bronze.total) + ' lignes',
       'Données brutes et traçabilité', '#B07A45'],
      ['Silver', fmt(status.silver.valid) + ' valides',
       fmt(status.silver.quarantined) + ' en quarantaine', '#2B6FE0'],
      ['Qualité', (q.overall_quality_score ?? '--') + ' / 100',
       'Porte : ' + (q.pipeline_gate || '—'),
       q.pipeline_gate === 'PASSED' ? '#159A5C' : '#E07B1F'],
      ['Gold', fmt(status.gold.fact_orders) + ' commandes',
       'Schéma en étoile SQLite, vues KPI', '#4F35D9'],
    ];
    document.getElementById('flow').innerHTML = steps.map(([name, value, detail, color]) => `
      <div class="step"><div class="step-bar" style="background:${color}"></div>
        <div class="name" style="color:${color}">${esc(name)}</div>
        <div class="value">${esc(value)}</div><div class="detail">${esc(detail)}</div></div>`).join('');

    document.getElementById('kpi-revenue').textContent = fmtEUR(status.gold.revenue);
    document.getElementById('kpi-orders').textContent = fmt(status.gold.fact_orders);
    document.getElementById('kpi-orders-note').textContent =
      fmt(status.gold.fact_web_events) + ' événements de navigation en Gold';
    document.getElementById('kpi-quality').textContent =
      q.overall_quality_score != null ? q.overall_quality_score + ' %' : '--';
    document.getElementById('kpi-quarantine').textContent =
      q.overall_quarantine_rate != null ? q.overall_quarantine_rate + ' %' : '--';
    sparkline(document.getElementById('revenue-spark'),
              daily.map(d => Number(d.total_revenue) || 0));

    const maxDaily = Math.max(1, ...daily.map(d => Number(d.total_revenue) || 0));
    document.getElementById('daily-chart').innerHTML = daily.length ? daily.map(d =>
      `<div class="col" title="${esc(d.full_date)} : ${esc(fmtEUR(d.total_revenue))} (${esc(fmt(d.total_orders))} commandes)"
        style="height:${Math.max(2, (Number(d.total_revenue) || 0) / maxDaily * 100)}%"></div>`).join('')
      : '<div class="empty">Aucune vente : exécuter le pipeline.</div>';
    document.getElementById('daily-first').textContent = daily.length ? daily[0].full_date : '';
    document.getElementById('daily-mid').textContent =
      daily.length > 2 ? daily[Math.floor(daily.length / 2)].full_date : '';
    document.getElementById('daily-last').textContent =
      daily.length ? daily[daily.length - 1].full_date : '';

    const catTotal = categories.reduce((sum, c) => sum + (Number(c.total_revenue) || 0), 0);
    document.getElementById('category-bars').innerHTML = categories.length
      ? categories.map((c, i) => {
          const value = Number(c.total_revenue) || 0;
          const pct = catTotal ? value / catTotal * 100 : 0;
          const color = PALETTE[i % PALETTE.length];
          return `<div class="cat-row">
            <div class="cat-icon" style="background:${color}1F;color:${color}">${TAG_ICON}</div>
            <div><div class="cat-name">${esc(c.category)}</div>
              <div class="cat-track"><div class="cat-fill"
                style="width:${pct.toFixed(1)}%;background:${color}"></div></div></div>
            <div class="cat-amount"><b>${esc(fmtEUR(value))}</b>
              <span>${pct.toFixed(1)} % du total</span></div></div>`;
        }).join('')
      : '<div class="empty">Aucune catégorie : exécuter le pipeline.</div>';

    funnelBars(document.getElementById('funnel-bars'),
      funnel.map(f => ({label: f.event_type, value: Number(f.event_count) || 0})));

    const metrics = Object.entries(q.dataset_metrics || {});
    document.getElementById('quality-rows').innerHTML = metrics.length
      ? metrics.map(([name, m]) => `
        <tr><td style="text-transform:capitalize;font-weight:700">${esc(name)}</td>
          <td class="num">${fmt(m.valid)}</td><td class="num">${fmt(m.quarantined)}</td>
          <td class="num">${esc(m.quarantine_rate_pct)} %</td>
          <td><span class="pill ${m.status === 'PASS' ? 'pass' : 'fail'}">${esc(m.status)}</span></td></tr>`).join('')
      : '<tr><td colspan="5" class="empty">Aucun audit : exécuter le pipeline.</td></tr>';
    const reasons = status.quarantine_reasons || [];
    document.getElementById('quarantine-reasons').innerHTML = reasons.length
      ? reasons.map(r => `<div class="reason-row"><span>${esc(r.reason)}</span>
          <b>${fmt(r.count)}</b></div>`).join('')
      : '<div class="empty">Aucun enregistrement en quarantaine.</div>';

    const done = status.checkpoint.completed_steps || [];
    document.getElementById('checkpoint-chips').innerHTML =
      ['bronze', 'silver', 'quality', 'gold'].map(step =>
        `<span class="chip ${done.includes(step) ? 'done' : ''}">
           ${done.includes(step) ? '✓' : '○'} ${esc(step)}</span>`).join('');
    document.getElementById('checkpoint-note').textContent = status.checkpoint.updated_at
      ? 'Dernier point de contrôle : ' + status.checkpoint.updated_at +
        ' — reprise possible par run --resume.'
      : 'Aucun point de contrôle : exécuter le pipeline.';

    document.getElementById('ops-elt').textContent = status.elt.clean_orders != null
      ? fmt(status.elt.clean_orders) + ' / ' + fmt(status.elt.raw_loaded) : '--';
    document.getElementById('ops-elt-note').textContent = status.elt.clean_orders != null
      ? 'Commandes propres ELT / lignes brutes en staging — ETL Gold : ' +
        fmt(status.gold.fact_orders)
      : 'Lancer : run-elt';
    document.getElementById('ops-stream').textContent = fmt(status.streaming.events_in_file);
    document.getElementById('ops-stream-note').textContent =
      'Événements dans le flux JSONL, offset de lecture : ' +
      fmt(status.streaming.offset) + ' octets';
    document.getElementById('ops-incoming').textContent = fmt(status.incoming.files);
    document.getElementById('ops-incoming-note').textContent =
      (status.incoming.by_type || []).map(t => t.type + ' : ' + t.count).join(' · ') ||
      'CSV, JSON et fichier plat JSONL';

    LOG_LINES = status.logs || [];
    renderLogs();
    setBanner('', '');
  } catch (err) {
    setBanner('error', 'Erreur de chargement des données : ' + err.message +
      '. Vérifier que le serveur est démarré, puis cliquer sur Actualiser.');
    LOG_LINES = [];
    renderLogs();
  }
}

async function runPipeline() {
  const btn = document.getElementById('run-btn');
  const label = document.getElementById('run-btn-label');
  btn.disabled = true;
  label.textContent = 'Exécution en cours…';
  setBanner('loading', 'Pipeline en cours d’exécution : Bronze → Silver → Qualité → Gold…');
  try {
    const response = await fetch('/api/v1/pipeline/run', {method: 'POST'});
    if (!response.ok) throw new Error('HTTP ' + response.status);
    await loadAll();
  } catch (err) {
    setBanner('error', 'Échec de l’exécution du pipeline : ' + err.message);
  } finally {
    btn.disabled = false;
    label.textContent = 'Exécuter le pipeline';
  }
}
loadAll();
</script>
</body>
</html>
"""
