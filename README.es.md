[English](README.md) | Español

# safe-trash

`safe-trash` mueve archivos y carpetas a la papelera en vez de borrarlos y apunta de dónde salió cada uno. Está pensado para scripts y procesos automáticos. Una segunda herramienta, `ownership-sweep`, ayuda a limpiar archivos antiguos que un proceso registró como desechables.

`safe-trash` solo acepta rutas, no opciones de `rm` como `-rf`. No hay un comando para restaurar: para recuperar algo, busca su ruta original en el registro y devuélvelo a su sitio.

- `bin/safe-trash`: mueve archivos o carpetas a la papelera en vez de borrarlos. Nombres únicos, una línea de registro por elemento (registro por defecto: `~/safe-trash.log` en macOS, `~/.local/share/Trash/safe-trash.log` en Linux), un archivo `.trashinfo` en Linux, los enlaces simbólicos se mueven como enlaces y rechaza `/`, `.`, `..`, nombres vacíos y `$HOME` (también con barras finales). Los nombres que empiezan por `-` se tratan con seguridad.
- `bin/ownership-sweep`: cada proceso registra lo que crea (`disposable` o `deliverable`). El barrido solo *propone* rutas desechables antiguas dentro del proyecto; aplicar exige una lista revisada y pasa por `safe-trash`.

Sitio de documentación: <https://mateopinto56-go.github.io/safe-trash/>

## Instalación

```sh
git clone https://github.com/mateopinto56-go/safe-trash.git && cd safe-trash
chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

Requiere bash y Python 3.8+ (solo biblioteca estándar). Configuración: `examples/config.example.env`.

## Ejemplo

```sh
safe-trash build/ old.log
ownership-sweep register ./myproject ./myproject/tmp --owner worker-1 --kind disposable
ownership-sweep sweep ./myproject --days 7 --json proposals.json
```

Revisa la lista de `proposals.json`. Después, aplícala:

```sh
ownership-sweep sweep ./myproject --days 7 --apply --only-list proposals.json
```

`build/`, `old.log` y `./myproject` son marcadores de tus propias rutas. `sweep` solo propone entradas desechables registradas hace más de `--days` días: justo después de `register`, `--days 7` escribe una lista vacía (`[]`) en `proposals.json` y no imprime nada. Para probarlo con algo recién registrado, usa `--days 0` en las dos órdenes `sweep`.

## Fallos con pérdida de datos en versiones anteriores

`v0.1.0`, y `main` antes de este arreglo, tienen dos fallos. Actualiza a la última versión.

- **`safe-trash` podía perder la ruta de origen.** Si no se podía escribir el registro (disco lleno, sin permiso), el elemento iba igual a la papelera y se daba por bueno. El archivo está en la papelera; solo falta saber de dónde venía. En Linux, mira también el archivo `.trashinfo`. Para listar lo que no tiene origen anotado, pon tus rutas en las dos variables (en Linux: `$HOME/.local/share/Trash/files` y `$HOME/.local/share/Trash/safe-trash.log`):

  ```sh
  trash="$HOME/.Trash" log="$HOME/safe-trash.log"
  for f in "$trash"/[0-9]*-[0-9]*-*; do grep -qF -- "${f##*/}" "$log" || printf 'sin origen anotado: %s\n' "$f"; done
  ```

  Si sale el propio patrón (`[0-9]*-…`) o `no matches found`, la papelera no tiene elementos así o tu terminal no tiene permiso para leerla.

- **`ownership-sweep` podía proponer una carpeta vieja con algo reciente o un entregable dentro.** Al aplicar esa lista, la carpeta entera iba a la papelera. Descarta las listas hechas con una versión anterior y vuelve a ejecutar `sweep`. Si ya aplicaste una, mira dentro de esas carpetas antes de vaciar la papelera.

## Límites conocidos

Aún sin arreglar. Revisa el contenido de cada carpeta antes de aplicar una lista. `ownership-sweep` todavía puede proponer una carpeta vieja, y al aplicar la lista se va todo lo que tiene dentro, cuando:

- contiene un archivo reciente que nadie registró, o registrado solo en el `.ledger` de un subproyecto;
- la línea de registro de lo reciente está dañada o su `ts` no es un número válido (una línea dañada se salta con un aviso y la salida sigue siendo 0);
- contiene un entregable antiguo en una subcarpeta que no tienes permiso para abrir;
- se registró hace tiempo y está dentro de una carpeta registrada hace poco: registrar una carpeta no protege las entradas más antiguas que contiene.

`safe-trash` dice `trashed:` si `mv` da por bueno el movimiento sin haberlo hecho; en ese caso el elemento sigue en su sitio. En el registro, un salto de línea en un nombre y un `\n` literal se ven igual.

## Pruebas

```sh
bash tests/run.sh
```

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=safe-trash)
