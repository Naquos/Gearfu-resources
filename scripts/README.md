# Portraits de monstres

`render_monsters.py` reconstruit un PNG transparent de 200 × 200 pixels depuis
une animation et son atlas dans `npcs.jar`. Il nécessite Python, Pillow et
NumPy. Il ne modifie pas les fichiers du jeu.

Le format ANM a été étudié notamment à l'aide du projet communautaire
[Rustfu](https://github.com/jac3km4/rustfu).

```powershell
python scripts\render_monsters.py "CHEMIN_VERS_WAKFU\contents\animations\npcs\npcs.jar" 1117105919
python scripts\render_monsters.py "CHEMIN_VERS_WAKFU\contents\animations\npcs\npcs.jar" 1117105919 --sprite 1_AnimStatique --frame 0 --output portrait.png
```

La première commande liste les animations disponibles. Certaines utilisent
`1_AnimStatique-Boucle` plutôt que `1_AnimStatique`. Les ressources importées
et les atlas multiples ne sont pas pris en charge.
