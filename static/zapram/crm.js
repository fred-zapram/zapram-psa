/* Zapram PSA : comportements légers, sans dépendance. */
/* Textes traduits posés par le serveur (json_script « psa-textes ») ; le français sert de clé. */
window.psaTexte = window.psaTexte || function (texte, valeurs) {
  var t = texte;
  try { var d = JSON.parse((document.getElementById("psa-textes") || {}).textContent || "{}"); t = d[texte] || texte; } catch (e) {}
  return t.replace(/%\((\w+)\)s/g, function (_, k) { return valeurs && k in valeurs ? valeurs[k] : ""; });
};
(function () {
  "use strict";
  var jeton = (document.querySelector('meta[name="csrf"]') || {}).content || "";

  function envoyer(url, donnees) {
    var corps = new URLSearchParams(donnees);
    return fetch(url, {
      method: "POST", body: corps, credentials: "same-origin",
      headers: { "X-CSRFToken": jeton, "X-Requested-With": "fetch" }
    }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }

  /* Thème clair / sombre */
  document.querySelectorAll("[data-theme-bascule]").forEach(function (b) {
    b.addEventListener("click", function () {
      var racine = document.documentElement;
      var sombre = racine.dataset.theme
        ? racine.dataset.theme === "dark"
        : window.matchMedia("(prefers-color-scheme: dark)").matches;
      racine.dataset.theme = sombre ? "light" : "dark";
      try { localStorage.setItem("zapram-theme", racine.dataset.theme); } catch (e) {}
    });
  });

  /* Barre latérale : libellés complets ou icônes seules, mémorisé dans le navigateur */
  var bascule = document.querySelector("[data-barre-bascule]");
  if (bascule) {
    var racineB = document.documentElement;
    var bulle = document.createElement("div");
    bulle.className = "bulle-barre"; bulle.hidden = true; bulle.setAttribute("aria-hidden", "true");
    document.body.appendChild(bulle);
    var courte = function () { return racineB.dataset.barre === "courte"; };
    var etat = function () { bascule.setAttribute("aria-expanded", courte() ? "false" : "true"); };
    var basculer = function () {
      if (courte()) delete racineB.dataset.barre; else racineB.dataset.barre = "courte";
      try { localStorage.setItem("zapram-barre", courte() ? "courte" : "longue"); } catch (e) {}
      bulle.hidden = true; etat();
    };
    etat();
    bascule.addEventListener("click", basculer);
    document.addEventListener("keydown", function (e) {
      if (e.key === "[" && !e.metaKey && !e.ctrlKey && !e.altKey
          && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)
          && !document.activeElement.isContentEditable) { e.preventDefault(); basculer(); }
    });
    /* En mode icônes, une bulle donne le nom du menu au survol ou au clavier */
    var montrer = function (e) {
      var el = e.target.closest && e.target.closest(".barre [data-libelle]");
      if (!el || !courte()) return;
      var r = el.getBoundingClientRect();
      bulle.textContent = el.dataset.libelle;
      bulle.style.left = (r.right + 10) + "px"; bulle.style.top = (r.top + r.height / 2) + "px";
      bulle.hidden = false;
    };
    var cacher = function (e) {
      var el = e.target.closest && e.target.closest(".barre [data-libelle]");
      if (el && (!e.relatedTarget || !el.contains(e.relatedTarget))) bulle.hidden = true;
    };
    var barre = document.querySelector(".barre");
    barre.addEventListener("mouseover", montrer); barre.addEventListener("mouseout", cacher);
    barre.addEventListener("focusin", montrer); barre.addEventListener("focusout", cacher);
    barre.addEventListener("scroll", function () { bulle.hidden = true; });
  }

  /* Menus <details> : se ferment au clic ailleurs ou avec Échap */
  document.addEventListener("click", function (e) {
    document.querySelectorAll("details.menu[open], .onglets-mobile details[open]").forEach(function (d) {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") document.querySelectorAll("details[open]").forEach(function (d) { d.removeAttribute("open"); });
    if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
      var c = document.querySelector(".cherche input"); if (c) { e.preventDefault(); c.focus(); }
    }
  });

  /* Confirmation avant suppression */
  document.querySelectorAll("[data-confirmer]").forEach(function (b) {
    b.addEventListener("click", function (e) { if (!window.confirm(b.dataset.confirmer)) e.preventDefault(); });
  });

  /* Filtres : envoi dès qu'on change une liste déroulante */
  document.querySelectorAll("[data-auto]").forEach(function (s) {
    s.addEventListener("change", function () { s.form.submit(); });
  });

  /* Kanban (pipeline, tâches de projet) : glisser-déposer. data-kanban = adresse, {id} = la carte */
  var kanban = document.querySelector("[data-kanban]");
  if (kanban) {
    var enVol = null;
    kanban.querySelectorAll(".carte").forEach(function (carte) {
      carte.addEventListener("dragstart", function (e) {
        enVol = carte; carte.classList.add("en-vol");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", carte.dataset.id);
      });
      carte.addEventListener("dragend", function () {
        carte.classList.remove("en-vol"); enVol = null;
        kanban.querySelectorAll(".survolee").forEach(function (c) { c.classList.remove("survolee"); });
      });
    });
    kanban.querySelectorAll(".colonne").forEach(function (colonne) {
      var corps = colonne.querySelector(".colonne-corps");
      colonne.addEventListener("dragover", function (e) {
        if (!enVol) return;
        e.preventDefault(); colonne.classList.add("survolee");
        var apres = null;
        corps.querySelectorAll(".carte:not(.en-vol)").forEach(function (c) {
          var b = c.getBoundingClientRect();
          if (apres === null && e.clientY < b.top + b.height / 2) apres = c;
        });
        var vide = corps.querySelector(".colonne-vide"); if (vide) vide.hidden = true;
        corps.insertBefore(enVol, apres);
      });
      colonne.addEventListener("dragleave", function (e) {
        if (!colonne.contains(e.relatedTarget)) colonne.classList.remove("survolee");
      });
      colonne.addEventListener("drop", function (e) {
        if (!enVol) return;
        e.preventDefault(); colonne.classList.remove("survolee");
        var ordre = Array.prototype.map.call(corps.querySelectorAll(".carte"), function (c) { return c.dataset.id; });
        envoyer((kanban.dataset.kanban || "/affaires/{id}/etape/").replace("{id}", enVol.dataset.id), { etape: colonne.dataset.etape, ordre: JSON.stringify(ordre) })
          .then(function (r) { if (r.aller) window.location.href = r.aller; else window.location.reload(); })
          .catch(function () { window.location.reload(); });
      });
    });
  }

  /* Proposition : une prestation du catalogue remplit la ligne, totaux en direct */
  var lignes = document.querySelector("[data-lignes]");
  if (lignes) {
    var catalogue = JSON.parse(document.getElementById("catalogue").textContent);
    var fr = function (n) { return n.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €"; };
    var nombre = function (v) { return parseFloat(String(v || "0").replace(",", ".")) || 0; };
    var totaux = function () {
      var ponctuel = 0, mensuel = 0;
      lignes.querySelectorAll("tr[data-ligne]").forEach(function (tr) {
        var suppr = tr.querySelector('input[name$="-DELETE"]');
        var remise = tr.querySelector('[name$="-remise"]');
        var t = nombre(tr.querySelector('[name$="-quantite"]').value) * nombre(tr.querySelector('[name$="-prix_unitaire"]').value)
          * (100 - (remise ? nombre(remise.value) : 0)) / 100;
        t = Math.round(t * 100) / 100;
        tr.querySelector("[data-total]").textContent = t ? fr(t) : "—";
        tr.style.opacity = suppr && suppr.checked ? .4 : 1;
        if (suppr && suppr.checked) return;
        if (tr.querySelector('[name$="-recurrent"]').checked) mensuel += t; else ponctuel += t;
      });
      document.querySelector("[data-total-ponctuel]").textContent = fr(ponctuel);
      document.querySelector("[data-total-mensuel]").textContent = fr(mensuel) + " / mois";
    };
    var brancher = function (tr) {
      tr.querySelector('[name$="-prestation"]').addEventListener("change", function (e) {
        var p = catalogue[e.target.value]; if (!p) return;
        tr.querySelector('[name$="-libelle"]').value = p.libelle;
        tr.querySelector('[name$="-prix_unitaire"]').value = p.prix;
        tr.querySelector('[name$="-recurrent"]').checked = p.recurrent;
        totaux();
      });
      tr.addEventListener("input", totaux); tr.addEventListener("change", totaux);
    };
    lignes.querySelectorAll("tr[data-ligne]").forEach(brancher);
    var ajouter = document.querySelector("[data-ajouter-ligne]");
    if (ajouter) ajouter.addEventListener("click", function () {
      var total = document.querySelector('[name="lignes-TOTAL_FORMS"]');
      var modele = document.getElementById("ligne-vide").innerHTML.replace(/__prefix__/g, total.value);
      var tbody = lignes.querySelector("tbody");
      tbody.insertAdjacentHTML("beforeend", modele);
      total.value = parseInt(total.value, 10) + 1;
      brancher(tbody.lastElementChild);
      tbody.lastElementChild.querySelector("select").focus();
    });
    totaux();
  }
  /* Nouveau client : recherche dans l'annuaire officiel et préremplissage */
  var annuaire = document.querySelector("[data-annuaire]");
  if (annuaire) {
    var champQ = annuaire.querySelector("input"), liste = annuaire.querySelector("[data-resultats]");
    var etat = annuaire.querySelector("[data-etat]"), minuteur = null, numero = 0, trouves = [];
    var dire = function (t) { etat.textContent = t; etat.hidden = !t; };
    var poser = function (nom, valeur) {
      var c = document.querySelector('form [name="' + nom + '"]');
      if (!c || valeur === null || valeur === undefined || valeur === "") return;
      c.value = valeur; c.classList.remove("rempli"); void c.offsetWidth; c.classList.add("rempli");
    };
    var chercher = function () {
      var q = champQ.value.trim(), moi = ++numero;
      if (q.length < 3) { liste.hidden = true; dire(""); return; }
      dire(psaTexte("Recherche…"));
      fetch(annuaire.dataset.annuaire + "?q=" + encodeURIComponent(q), { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (moi !== numero) return;
          liste.textContent = "";
          if (d.erreur) { liste.hidden = true; dire(d.erreur); return; }
          trouves = d.resultats || [];
          if (!trouves.length) { liste.hidden = true; dire(psaTexte("Aucune entreprise trouvée. Saisie manuelle ci-dessous.")); return; }
          dire("");
          trouves.forEach(function (r, i) {
            var li = document.createElement("li"), b = document.createElement("button");
            b.type = "button"; b.dataset.i = i;
            var corps = document.createElement("span"); corps.className = "corps";
            var titre = document.createElement("span"); titre.className = "titre"; titre.textContent = r.nom;
            var meta = document.createElement("span"); meta.className = "meta";
            meta.textContent = ["SIREN " + r.siren, [r.code_postal, r.commune].filter(Boolean).join(" "), r.secteur]
              .filter(Boolean).join(" · ");
            corps.appendChild(titre); corps.appendChild(meta); b.appendChild(corps);
            var marque = !r.active ? [psaTexte("Cessée"), "alerte"] : r.deja ? [psaTexte("Déjà dans le CRM"), "attention"] : null;
            if (marque) { var p = document.createElement("span"); p.className = "pastille pastille--" + marque[1];
              p.textContent = marque[0]; b.appendChild(p); }
            li.appendChild(b); liste.appendChild(li);
          });
          liste.hidden = false;
        })
        .catch(function () { if (moi === numero) { liste.hidden = true; dire(psaTexte("L'annuaire ne répond pas. Saisie manuelle possible.")); } });
    };
    champQ.addEventListener("input", function () { clearTimeout(minuteur); minuteur = setTimeout(chercher, 350); });
    champQ.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); clearTimeout(minuteur); chercher(); } });
    liste.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      var r = trouves[b.dataset.i];
      if (r.categorie) poser("categorie", r.categorie); poser("nom", r.nom); poser("siren", r.siren); poser("secteur", r.secteur);
      poser("effectif", r.effectif); poser("adresse", r.adresse); poser("code_postal", r.code_postal); poser("commune", r.commune);
      liste.hidden = true;
      dire((r.dirigeant ? psaTexte("Fiche préremplie avec %(nom)s (dirigeant : %(dirigeant)s).", { nom: r.nom, dirigeant: r.dirigeant + (r.qualite ? ", " + r.qualite : "") })
        : psaTexte("Fiche préremplie avec %(nom)s.", { nom: r.nom })) + " " + psaTexte("Vérifier puis enregistrer."));
      var nom = document.querySelector('form [name="nom"]'); if (nom) nom.focus();
    });
  }
})();

/* Barre latérale : chacun range les modules dans l'ordre qu'il veut (souris, doigt ou clavier). */
(function () {
  "use strict";
  var nav = document.querySelector(".nav[data-menu-ordre]");
  if (!nav) return;
  var annonce = nav.querySelector("[data-menu-annonce]");
  var jeton = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  var groupes = function () {
    return Array.prototype.slice.call(nav.querySelectorAll(".nav-groupe[data-module]"))
      .sort(function (a, b) { return (+a.style.order || 0) - (+b.style.order || 0); });
  };
  var nom = function (g) { return g.querySelector(".nav-titre .libelle").textContent; };
  function ranger(liste) { liste.forEach(function (g, i) { g.style.order = i + 1; }); }
  function enregistrer(liste) {
    var corps = new URLSearchParams({ ordre: JSON.stringify(liste.map(function (g) { return g.dataset.module; })) });
    fetch(nav.dataset.menuOrdre, { method: "POST", body: corps, credentials: "same-origin",
      headers: { "X-CSRFToken": jeton, "X-Requested-With": "fetch" } }).catch(function () {});
  }

  /* Clavier : flèches haut et bas sur le titre du module. */
  nav.addEventListener("keydown", function (e) {
    var t = e.target.closest && e.target.closest("[data-poignee]");
    if (!t || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    var liste = groupes(), g = t.parentNode, i = liste.indexOf(g), j = e.key === "ArrowUp" ? i - 1 : i + 1;
    if (j < 0 || j >= liste.length) return;
    liste.splice(i, 1); liste.splice(j, 0, g); ranger(liste); enregistrer(liste); t.focus();
    if (annonce) annonce.textContent = nom(g) + " : position " + (j + 1) + " sur " + liste.length;
  });

  /* Glisser-déposer au pointeur (souris et écran tactile). */
  var tire = null;
  nav.addEventListener("pointerdown", function (e) {
    var t = e.target.closest && e.target.closest("[data-poignee]");
    if (!t || e.button > 0 || document.documentElement.dataset.barre === "courte") return;
    var g = t.parentNode;
    tire = { g: g, depart: e.clientY, actif: false, id: e.pointerId, liste: groupes() };
    t.setPointerCapture(e.pointerId);
  });
  nav.addEventListener("pointermove", function (e) {
    if (!tire || e.pointerId !== tire.id) return;
    var dy = e.clientY - tire.depart;
    if (!tire.actif) {
      if (Math.abs(dy) < 5) return;
      tire.actif = true; tire.g.classList.add("deplace"); nav.classList.add("en-deplacement");
    }
    // Place le module à l'endroit du pointeur, puis le fait suivre le doigt.
    var autres = tire.liste.filter(function (x) { return x !== tire.g; });
    var avant = tire.g.getBoundingClientRect().top - (parseFloat(tire.g.style.transform.replace(/[^-\d.]/g, "")) || 0);
    var rang = autres.length;
    for (var k = 0; k < autres.length; k++) {
      var r = autres[k].getBoundingClientRect();
      if (e.clientY < r.top + r.height / 2) { rang = k; break; }
    }
    autres.splice(rang, 0, tire.g); ranger(autres); tire.liste = autres;
    var apres = tire.g.getBoundingClientRect().top - (parseFloat(tire.g.style.transform.replace(/[^-\d.]/g, "")) || 0);
    tire.depart += apres - avant;
    tire.g.style.transform = "translateY(" + (e.clientY - tire.depart) + "px)";
  });
  function finir(e) {
    if (!tire || e.pointerId !== tire.id) return;
    var t = tire; tire = null;
    if (!t.actif) return;
    t.g.classList.remove("deplace"); nav.classList.remove("en-deplacement"); t.g.style.transform = "";
    enregistrer(t.liste);
    if (annonce) annonce.textContent = nom(t.g) + " : position " + (t.liste.indexOf(t.g) + 1) + " sur " + t.liste.length;
  }
  nav.addEventListener("pointerup", finir);
  nav.addEventListener("pointercancel", finir);
  // Un glisser ne doit pas ouvrir le lien qui se trouve sous le pointeur.
  nav.addEventListener("click", function (e) { if (nav.classList.contains("en-deplacement")) e.preventDefault(); }, true);
})();

/* Barre latérale : chacun replie ou déplie les groupes ; l'état est gardé sur le serveur. */
(function () {
  "use strict";
  var nav = document.querySelector(".nav[data-menu-replis]");
  if (!nav) return;
  var jeton = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  var annonce = nav.querySelector("[data-menu-annonce]");
  function code(g) { return g.dataset.module || g.dataset.repliCode; }
  function enregistrer() {
    var replis = Array.prototype.map.call(nav.querySelectorAll(".nav-groupe--replie"), code).filter(Boolean);
    fetch(nav.dataset.menuReplis, { method: "POST", credentials: "same-origin",
      body: new URLSearchParams({ replis: JSON.stringify(replis) }),
      headers: { "X-CSRFToken": jeton, "X-Requested-With": "fetch" } }).catch(function () {});
  }
  function basculer(t) {
    var g = t.parentNode, replie = g.classList.toggle("nav-groupe--replie");
    t.setAttribute("aria-expanded", replie ? "false" : "true");
    if (annonce) annonce.textContent = t.querySelector(".libelle").textContent + " " + (replie ? psaTexte("replié") : psaTexte("déplié"));
    enregistrer();
  }
  nav.addEventListener("keydown", function (e) {
    var t = e.target.closest && e.target.closest("[data-repli]");
    if (!t || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault(); basculer(t);
  });
  // Un clic sans glisser replie ; un glisser (5 px et plus) déplace le module.
  var depart = null;
  nav.addEventListener("pointerdown", function (e) {
    var t = e.target.closest && e.target.closest("[data-repli]");
    depart = t && e.button <= 0 ? { t: t, x: e.clientX, y: e.clientY } : null;
  });
  nav.addEventListener("pointerup", function (e) {
    if (!depart) return;
    var d = depart; depart = null;
    if (document.documentElement.dataset.barre === "courte") return;
    if (Math.abs(e.clientY - d.y) < 5 && Math.abs(e.clientX - d.x) < 5) basculer(d.t);
  });
  nav.addEventListener("pointercancel", function () { depart = null; });
})();

/* Chrono : l'affichage défile côté navigateur, le serveur garde l'heure de départ. */
(function () {
  "use strict";
  var compteurs = [];
  document.querySelectorAll("[data-chrono]").forEach(function (el) {
    var aff = el.querySelector("[data-chrono-temps]");
    if (!aff) return;
    compteurs.push({ el: el, aff: aff, depart: Date.now() - (parseInt(el.dataset.secondes, 10) || 0) * 1000,
                     marche: el.dataset.marche === "1", min: el.querySelector("[data-chrono-minutes]") });
  });
  function texte(s) {
    var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
    var mm = (m < 10 ? "0" : "") + m, xx = (x < 10 ? "0" : "") + x;
    return h ? h + ":" + mm + ":" + xx : mm + ":" + xx;
  }
  function tic() {
    compteurs.forEach(function (c) {
      if (!c.marche) return;
      var s = Math.floor((Date.now() - c.depart) / 1000);
      c.aff.textContent = texte(s);
      if (c.min && !c.min.dataset.touche) c.min.value = Math.max(1, Math.round(s / 60));
    });
  }
  if (compteurs.some(function (c) { return c.marche; })) setInterval(tic, 1000);
  document.querySelectorAll("[data-chrono-minutes]").forEach(function (i) {
    i.addEventListener("input", function () { i.dataset.touche = "1"; });
  });

  /* « Arrêter » déplie le formulaire d'enregistrement du temps. */
  document.querySelectorAll("[data-chrono-arret]").forEach(function (b) {
    var f = document.getElementById(b.getAttribute("aria-controls"));
    if (!f) return;
    b.addEventListener("click", function () {
      var ouvert = f.hidden;
      f.hidden = !ouvert;
      b.setAttribute("aria-expanded", ouvert ? "true" : "false");
      if (ouvert) { var m = f.querySelector("[data-chrono-minutes]"); if (m) m.focus(); }
    });
  });

  /* Invitation flottante : « Pas maintenant » ou Échap la masque pour cette fiche jusqu'à la fin de la session. */
  document.querySelectorAll("[data-chrono-invitation]").forEach(function (inv) {
    var cle = "zapram-chrono-plus-tard:" + inv.dataset.chronoInvitation;
    function masquer() { inv.hidden = true; document.removeEventListener("keydown", echap); }
    function echap(e) { if (e.key === "Escape") { masquer(); try { sessionStorage.setItem(cle, "1"); } catch (x) {} } }
    try { if (sessionStorage.getItem(cle)) { masquer(); return; } } catch (e) {}
    document.addEventListener("keydown", echap);
    var b = inv.querySelector("[data-chrono-plus-tard]");
    if (b) b.addEventListener("click", function () {
      masquer();
      try { sessionStorage.setItem(cle, "1"); } catch (e) {}
    });
  });
  /* Onglet Contacts d'une fiche client : recherche, filtres, sélection pour l'invitation */
  document.querySelectorAll("[data-contacts]").forEach(function (bloc) {
    var lignes = Array.prototype.slice.call(bloc.querySelectorAll("[data-contact]"));
    var recherche = bloc.querySelector("[data-contacts-recherche]");
    var aucun = bloc.querySelector("[data-contacts-aucun]");
    var inviter = bloc.querySelector("[data-contacts-inviter]");
    var tout = bloc.querySelector("[data-contacts-tout]");
    var filtre = "";
    function sans(t) { return t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
    function correspond(l) {
      if (filtre === "cle" || filtre === "contrat" || filtre === "facturation") return (" " + (l.dataset.roles || "") + " ").indexOf(" " + filtre + " ") !== -1;
      if (filtre === "portail") return l.dataset.etat === "manager" || l.dataset.etat === "utilisateur";
      return !filtre || l.dataset.etat === filtre;
    }
    function compter() {
      if (!inviter) return;
      var n = bloc.querySelectorAll('[data-contact]:not([hidden]) input[name="contact"]:checked').length;
      inviter.disabled = !n;
      inviter.querySelector("[data-contacts-nb]").textContent = n ? " (" + n + ")" : "";
    }
    function appliquer() {
      var mots = sans(recherche ? recherche.value.trim() : "").split(/\s+/).filter(Boolean);
      var visibles = 0;
      lignes.forEach(function (l) {
        var texte = sans(l.dataset.texte || "");
        var ok = correspond(l) && mots.every(function (m) { return texte.indexOf(m) !== -1 || texte.replace(/\s/g, "").indexOf(m) !== -1; });
        l.hidden = !ok;
        if (!ok) { var c = l.querySelector('input[name="contact"]'); if (c) c.checked = false; }
        if (ok) visibles++;
      });
      if (aucun) aucun.hidden = visibles > 0;
      compter();
    }
    if (recherche) recherche.addEventListener("input", appliquer);
    bloc.querySelectorAll("[data-filtre]").forEach(function (b) {
      b.addEventListener("click", function () {
        filtre = b.dataset.filtre;
        bloc.querySelectorAll("[data-filtre]").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        appliquer();
      });
    });
    bloc.addEventListener("change", function (e) {
      if (e.target === tout) {
        bloc.querySelectorAll('[data-contact]:not([hidden]) input[name="contact"]').forEach(function (c) { c.checked = tout.checked; });
      }
      compter();
    });
  });
})();
