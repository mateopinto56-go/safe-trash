[English](README.md) | Español

# safe-trash

`safe-trash` mueve archivos y carpetas a la papelera en vez de borrarlos y apunta de dónde salió cada uno. Está pensado para scripts y procesos automáticos. Una segunda herramienta, `ownership-sweep`, ayuda a limpiar archivos antiguos que un proceso registró como desechables.

`safe-trash` solo acepta rutas, no opciones de `rm` como `-rf`. No hay un comando para restaurar: para recuperar algo, busca su ruta original en el registro y devuélvelo a su sitio.

- `bin/safe-trash`: mueve archivos o carpetas a la papelera en vez de borrarlos. Nombres únicos, una línea de registro por elemento (registro por defecto: `~/safe-trash.log` en macOS, `~/.local/share/Trash/safe-trash.log` en Linux), un archivo `.trashinfo` en Linux (si no se puede escribir la línea del registro o ese archivo, el elemento se queda en su sitio), los enlaces simbólicos se mueven como enlaces y rechaza `/`, `.`, `..`, nombres vacíos, `$HOME` y cualquier carpeta que contenga `$HOME` (también con barras finales). La carpeta personal que el sistema tiene para tu usuario se protege igual, diga lo que diga `HOME`, y se usa si `HOME` está vacío o sin definir, como en algunas tareas programadas. Si tampoco la hay, no se mueve nada. Los nombres que empiezan por `-` se tratan con seguridad. Códigos de salida: `0` se movió todo, `1` algo no se movió, `2` no diste ninguna ruta.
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

`v0.1.0` tiene seis fallos, y `v0.1.1` todavía tiene los cuatro últimos. Actualiza a la `v0.2.0` o posterior.

- **`safe-trash` podía perder la ruta de origen.** Si no se podía escribir el registro (disco lleno, sin permiso), el elemento iba igual a la papelera y se daba por bueno. El archivo está en la papelera; solo falta saber de dónde venía. En Linux, mira también el archivo `.trashinfo`. Para listar lo que no tiene origen anotado, pon tus rutas en las dos variables (en Linux: `$HOME/.local/share/Trash/files` y `$HOME/.local/share/Trash/safe-trash.log`):

  ```sh
  trash="$HOME/.Trash" log="$HOME/safe-trash.log"
  for f in "$trash"/[0-9]*-[0-9]*-*; do grep -qF -- "${f##*/}" "$log" || printf 'sin origen anotado: %s\n' "$f"; done
  ```

  Si sale el propio patrón (`[0-9]*-…`) o `no matches found`, la papelera no tiene elementos así o tu terminal no tiene permiso para leerla.

- **`ownership-sweep` podía proponer una carpeta vieja con algo reciente o un entregable dentro.** Al aplicar esa lista, la carpeta entera iba a la papelera. Descarta las listas hechas con una versión anterior y vuelve a ejecutar `sweep`. Si ya aplicaste una, mira dentro de esas carpetas antes de vaciar la papelera.

- **`ownership-sweep` podía llevarse archivos que nadie registró.** Al aplicar una carpeta se iba todo lo que tenía dentro, también lo que alguien añadió o editó después de registrarla, y un archivo nuevo con un nombre ya registrado también se iba. Ahora `register` anota lo que hay, y `sweep` conserva lo que no esté igual y lo avisa. Las entradas hechas con una versión anterior no tienen esa nota, así que se conservan: registra de nuevo esas rutas.

- **`safe-trash` podía llevarse tu carpeta personal dentro de otra.** Rechazaba `$HOME`, pero no una carpeta que lo contiene, como `/data` si tu carpeta personal es `/data/users/me`. Si podías escribir ahí y la papelera estaba fuera de esa carpeta, se movía todo, también tu carpeta personal. Con `HOME` vacío pasaba lo mismo. Ahora rechaza todas las carpetas por encima de tu carpeta personal.

- **Las dos herramientas podían llevarse otro archivo si la ruta tenía `..` detrás de un enlace simbólico.** `enlace/../x` es el `x` que está junto al destino del enlace, pero se llevaban el `x` que está junto al enlace. Mira las rutas de las listas que aplicaste y del registro.

- **`ownership-sweep` podía llevarse algo que habías quitado de la lista.** En un disco que no distingue mayúsculas, como el de casi todos los Mac, pasaba si su carpeta se registró con otras mayúsculas (`Out` y `out/keep.txt`) o con la tilde guardada de otra forma. El archivo está dentro de esa carpeta, en la papelera.

## Límites conocidos

Registra una ruta cuando esté terminada: si un proceso sigue escribiendo en ella, `sweep` la conserva hasta que la registres de nuevo, y su antigüedad cuenta desde ese momento. Revisa el contenido de cada carpeta antes de aplicar una lista; abrirla en Finder puede añadir un `.DS_Store`, que cuenta como un cambio. `sweep --apply` vuelve a mirar justo antes de cada movimiento: si una ruta cambió, o se registró algo mientras tanto, la conserva. También conserva una ruta que se registró otra vez después de hacer la lista, salvo que hayas escrito la lista a mano con rutas sueltas. Conserva además las rutas de una lista hecha con una versión anterior, que no dice cuándo se registraron. Si algo de la lista se conserva por estos motivos, la salida es 1. De cualquier otra ruta de la lista que no se mueve solo se avisa, con el motivo, y la salida es 0: por ejemplo, ya había cambiado antes de empezar `--apply`, no está registrada, ya no está ahí, se registró hace menos de `--days` días o algo de dentro no está en la lista. `ownership-sweep` todavía puede llevarse algo que quieres cuando:

- ya estaba dentro de la carpeta cuando se registró como desechable: todo cuenta como registrado, lo hiciera quien lo hiciera, también si está registrado solo en el `.ledger` de un subproyecto;
- la línea del `.ledger` que lo marca como entregable o reciente está dañada (una línea dañada se salta con un aviso y la salida sigue siendo 0);
- se registró hace tiempo y está dentro de una carpeta registrada hace poco: registrar una carpeta no protege las entradas más antiguas que contiene;
- se editó sin cambiar su tamaño ni su fecha de modificación, o llega en el instante entre la comprobación y el movimiento.

Una ruta que no existe tal como la escribiste, como `noexiste/../x`, se registra con un aviso, pero lo que haya ahí, y cada carpeta que lo contiene, se conserva hasta que lo registres con su propia ruta.

`safe-trash` dice `trashed:` si `mv` da por bueno el movimiento sin haberlo hecho; en ese caso el elemento sigue en su sitio. En el registro, un salto de línea en un nombre y un `\n` literal se ven igual.

## Pruebas

```sh
bash tests/run.sh
```

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=safe-trash)
