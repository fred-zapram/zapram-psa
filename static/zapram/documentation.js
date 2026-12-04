/* Documentation clients : outils de l'éditeur et lecture des secrets à la demande. */
/* Textes traduits posés par le serveur (json_script « psa-textes ») ; le français sert de clé. */
window.psaTexte = window.psaTexte || function (texte, valeurs) {
  var t = texte;
  try { var d = JSON.parse((document.getElementById("psa-textes") || {}).textContent || "{}"); t = d[texte] || texte; } catch (e) {}
  return t.replace(/%\((\w+)\)s/g, function (_, k) { return valeurs && k in valeurs ? valeurs[k] : ""; });
};
(function () {
  "use strict";
  var texte = document.getElementById("doc-contenu");
  function inserer(t) {
    if (!texte) return;
    var a = texte.selectionStart, b = texte.selectionEnd;
    texte.setRangeText(t, a, b, "end");
    texte.focus();
  }
  document.querySelectorAll("[data-inserer]").forEach(function (b) {
    b.addEventListener("click", function () { inserer(b.dataset.inserer); });
  });
  var trame = document.getElementById("doc-trame");
  document.querySelectorAll("[data-trame]").forEach(function (b) {
    b.addEventListener("click", function () {
      inserer((texte.value.trim() ? "\n\n" : "") + JSON.parse(trame.textContent));
    });
  });
  document.querySelectorAll("[data-secret-nouveau]").forEach(function (b) {
    b.addEventListener("click", function () {
      var cle = window.prompt(psaTexte("Clé du secret (titre de l'élément dans 1Password) :"), "");
      if (cle && /^[A-Za-z0-9_.-]+$/.test(cle)) inserer("{{secret:" + cle + "}}");
      else if (cle) window.alert(psaTexte("Lettres, chiffres, _ . - uniquement."));
    });
  });
  if (texte) {
    document.addEventListener("keydown", function (e) {
      if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); texte.form.submit(); }
    });
  }

  /* Secrets : lus dans 1Password au clic, affichés 15 s, jamais gardés. */
  var csrf = (document.querySelector('meta[name="csrf"]') || {}).content;
  function lire(url, action) {
    var corps = new FormData(); corps.append("action", action);
    return fetch(url, { method: "POST", body: corps, headers: { "X-CSRFToken": csrf }, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.erreur || psaTexte("Lecture impossible")); return j.valeur; }); });
  }
  document.querySelectorAll("[data-secret]").forEach(function (p) {
    var v = p.querySelector(".secret-valeur"), masque = v.textContent, minuterie;
    p.querySelector("[data-voir]").addEventListener("click", function () {
      lire(p.dataset.secret, "affichage").then(function (val) {
        v.textContent = val || "(vide)"; clearTimeout(minuterie);
        minuterie = setTimeout(function () { v.textContent = masque; }, 15000);
      }).catch(function (e) { window.alert(e.message); });
    });
    p.querySelector("[data-copier]").addEventListener("click", function () {
      lire(p.dataset.secret, "copie").then(function (val) { return navigator.clipboard.writeText(val); })
        .then(function () { var b = p.querySelector("[data-copier]"); b.textContent = psaTexte("copié"); setTimeout(function () { b.textContent = psaTexte("copier"); }, 1500); })
        .catch(function (e) { window.alert(e.message || psaTexte("Copie impossible")); });
    });
  });
})();
