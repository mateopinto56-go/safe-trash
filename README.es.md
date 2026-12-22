[English](README.md) | Español

# safe-trash

Borrado recuperable para scripts y procesos automáticos, más un pequeño registro de propiedad para limpiar solo lo que cada proceso creó.

- `bin/safe-trash`: mueve archivos o carpetas a la papelera en vez de borrarlos. Nombres únicos, una línea de registro por elemento (registro por defecto: `~/safe-trash.log` en macOS, `~/.local/share/Trash/safe-trash.log` en Linux), un archivo `.trashinfo` en Linux, los enlaces simbólicos se mueven como enlaces y rechaza `/`, `.`, `..`, nombres vacíos y `$HOME` (también con barras finales). Los nombres que empiezan por `-` se tratan con seguridad.
- `bin/ownership-sweep`: cada proceso registra lo que crea (`disposable` o `deliverable`). El barrido solo *propone* rutas desechables antiguas dentro del proyecto; aplicar exige una lista revisada y pasa por `safe-trash`.

Sitio de documentación: <https://mateopinto56-go.github.io/safe-trash/>

## Instalación

```sh
git clone <este repositorio> && cd safe-trash
chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

Requiere bash y Python 3.8+ (solo biblioteca estándar). Configuración: `examples/config.example.env`.

## Ejemplo

```sh
safe-trash build/ old.log
ownership-sweep register ./myproject ./myproject/tmp --owner worker-1 --kind disposable
ownership-sweep sweep ./myproject --days 7 --json proposals.json   # revisa la lista
ownership-sweep sweep ./myproject --days 7 --apply --only-list proposals.json
```

`build/`, `old.log` y `./myproject` son marcadores de tus propias rutas. `sweep` solo propone entradas desechables registradas hace más de `--days` días: justo después de `register`, `--days 7` escribe una lista vacía (`[]`) en `proposals.json` y no imprime nada. Para probarlo con algo recién registrado, usa `--days 0` en las dos órdenes `sweep`.

## Fallos con pérdida de datos en versiones anteriores

`v0.1.0`, y `main` antes de este arreglo, tienen dos fallos. Actualiza a la última versión.

- **`safe-trash` podía perder la ruta de origen.** Si no se podía escribir el registro (disco lleno, sin permiso), el elemento iba igual a la papelera y se daba por bueno. El archivo está en la papelera; solo falta saber de dónde venía. En Linux, mira también el archivo `.trashinfo`. Para listar lo que no tiene origen anotado, pon tus rutas en las dos variables:

  ```sh
  trash="$HOME/.Trash" log="$HOME/safe-trash.log"   # Linux: ~/.local/share/Trash/files y ~/.local/share/Trash/safe-trash.log
  for f in "$trash"/[0-9]*-[0-9]*-*; do grep -qF -- "${f##*/}" "$log" || printf 'sin origen anotado: %s\n' "$f"; done
  ```

- **`ownership-sweep` podía proponer una carpeta vieja con algo reciente o un entregable dentro.** Al aplicar esa lista, la carpeta entera iba a la papelera. Descarta las listas hechas con una versión anterior y vuelve a ejecutar `sweep`. Si ya aplicaste una, mira dentro de esas carpetas antes de vaciar la papelera.

`ownership-sweep` solo conoce lo registrado. Un archivo reciente que nadie registró se va con su carpeta vieja: revisa el contenido de cada carpeta antes de aplicar una lista.

## Pruebas

```sh
bash tests/run.sh
```

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=safe-trash)
