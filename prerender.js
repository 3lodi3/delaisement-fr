// Fabrique la page d'accueil « toute faite » à la publication : le HTML est écrit dans la page,
// sans JavaScript à exécuter par les visiteurs ni par les moteurs de recherche (écoconception et référencement).
// Usage : node prerender.js _site/index.html
const fs = require("fs");
const vm = require("vm");

const file = process.argv[2] || "_site/index.html";
let page = fs.readFileSync(file, "utf8");

const m = page.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error("prerender : aucun script trouvé dans " + file); process.exit(1); }

let rendered = null;
const app = { set innerHTML(v) { rendered = v; } };
vm.runInNewContext(m[1], { document: { getElementById: id => (id === "app" ? app : null) }, console });
if (!rendered) { console.error("prerender : la page n'a rien produit."); process.exit(1); }

// L'adresse mail n'est jamais écrite en clair dans le HTML (contre les robots qui collectent les adresses) :
// le lien est complété au chargement par un tout petit script.
const mail = /mailto:[^"]+/g;
const nbMail = (rendered.match(mail) || []).length;
rendered = rendered.replace(/href="mailto:[^"]+"/g, 'href="#contact" data-mail');
const hydrate = '<script>document.querySelectorAll("[data-mail]").forEach(function(a){a.href="mailto:"+["elodie","delaisement.fr"].join("@")})</script>';

page = page
  .replace('<div id="app"></div>', '<div id="app">' + rendered + "</div>")
  .replace(m[0], hydrate)
  .replace(/<noscript>[\s\S]*?<\/noscript>\n?/, "");  // la page n'a plus besoin de JavaScript
fs.writeFileSync(file, page);
console.log("prerender : accueil fabriqué (" + Math.round(rendered.length / 1024) + " Ko de HTML, " + nbMail + " lien(s) mail protégé(s))");
