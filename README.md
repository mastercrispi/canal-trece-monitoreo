# Script de feeds del monitoreo de Canal Trece

Lee los feeds de medios y fuentes oficiales tres veces al día (hacia las 7:10, 11:10 y 3:10, hora de Colombia), agrupa los titulares por tema, propone eje y lugar, revisa si canaltrece.com.co ya tiene algo parecido y deja el resultado en `informes/ultimo.md`. Corre gratis en GitHub Actions.

## Montaje (una sola vez)

1. Repositorio privado (ya creado: mastercrispi/canal-trece-monitoreo).
2. Copiar en la raíz `feeds.py` y crear la carpeta `informes/`.
3. Copiar `feeds.yml` en `.github/workflows/feeds.yml`.
4. En el repositorio, Settings → Actions → General → Workflow permissions: «Read and write permissions».
5. Correrlo a mano la primera vez (Actions → Revisar feeds → Run workflow) y revisar en `informes/ultimo.md` la sección «No se pudo leer».

## Mantenimiento

- Agregar o quitar medios en la lista `FUENTES` de `feeds.py` y en el registro de fuentes del proyecto.
- Ajustar las palabras de cada eje en `EJES` y de cada departamento en `LUGARES` cuando la clasificación falle.
- El eje que propone el script es una primera pasada por palabras; la pasada de monitoreo lo confirma con la guía de ejes.

## Prueba local

```
python feeds.py --sin-estado --horas 48
```
