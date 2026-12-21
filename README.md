# delaisement.fr

Portfolio d’Elodie Delaisement, publié avec GitHub Pages.

## Ajouter un article

1. Ouvre **app.pagescms.org**, connecte-toi avec GitHub et choisis ce dépôt.
2. Dans **Articles et conférences**, crée une entrée : titre, date, type, résumé, texte.
3. Pour chaque image : renseigne son **texte alternatif** (ce qu’on voit sur l’image).
   Les images sont **optimisées automatiquement** à la publication : converties en WebP et réduites à 1 600 px de large au plus. Inutile de les compresser avant de les envoyer.
4. Décoche **Brouillon** et enregistre : le site se met à jour en 1 à 2 minutes.

Si le texte alternatif d’une image manque, la publication est refusée et le site en ligne reste inchangé
(un e-mail de GitHub signale l’échec, avec la raison).

## Fonctionnement

- `content/articles/*.md` : les articles, au format Markdown.
- `build.py` : fabrique le site (`_site/`) : pages d’articles et liste de l’accueil.
- `.github/workflows/pages.yml` : lance `build.py` puis publie, à chaque enregistrement.
- `.pages.yml` : réglages de l’interface Pages CMS.
- `index.html`, `articles/*.html` : le portfolio et les articles déjà publiés, modifiés à la main.

## Référencement

- `build.py` ajoute à chaque article sa description, son adresse canonique, son aperçu de partage et ses données structurées, et fabrique `sitemap.xml`.
- `prerender.js` écrit le contenu de l’accueil directement dans la page à la publication (aucun JavaScript nécessaire pour la lire).
- `robots.txt`, `og-image.jpg` et les icônes sont à la racine.
