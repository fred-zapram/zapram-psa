/* Logo animé du thème (clés symbole_anime et logo_blanc_anime de theme.json, voir config/theme.py).
   L'animation se joue au chargement de la page, puis une fois par geste de défilement : un geste
   commence après un moment sans défilement, et l'animation ne repart qu'après un temps de repos.
   Rien ne bouge si la personne a demandé de réduire les animations. */
(function () {
  "use strict";
  var logos = document.querySelectorAll("svg.logo-anime");
  if (!logos.length) return;
  var calme = window.matchMedia("(prefers-reduced-motion: reduce)");
  var DUREE = 2200, REPOS = 800, FIN_GESTE = 400, ARRIVEE = 250;
  var fin = -Infinity, dernierDefilement = -Infinity, minuterie = 0;

  function poser(actif, retard) {
    for (var i = 0; i < logos.length; i++) {
      logos[i].style.setProperty("--zp-retard", retard + "ms");
      logos[i].classList.toggle("logo-joue", actif);
    }
  }

  function jouer(retard) {
    var maintenant = performance.now();
    if (calme.matches || document.hidden || maintenant < fin + REPOS) return;
    fin = maintenant + retard + DUREE;
    poser(true, retard);
    clearTimeout(minuterie);
    minuterie = setTimeout(function () { poser(false, 0); }, retard + DUREE + 50);
  }

  window.addEventListener("scroll", function () {
    var maintenant = performance.now();
    if (maintenant - dernierDefilement > FIN_GESTE) jouer(0);
    dernierDefilement = maintenant;
  }, { passive: true });

  /* Retour arrière depuis le cache du navigateur : c'est aussi un chargement de page */
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    poser(false, 0);
    fin = -Infinity;
    requestAnimationFrame(function () { jouer(ARRIVEE); });
  });

  jouer(ARRIVEE);
})();
