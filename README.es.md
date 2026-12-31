[English](README.md) | Español

# safe-trash

`safe-trash` mueve archivos y carpetas a la papelera en vez de borrarlos y apunta de dónde salió cada uno. Está pensado para scripts y procesos automáticos.

![Una terminal: safe-trash mueve la carpeta build y el archivo old.log a la papelera, los dos aparecen allí, y se niega a mover la carpeta personal.](docs/demo.svg)

- Para recuperar algo, usa `safe-trash --restore <ruta>` con la ruta que tenía. Devuelve lo último de esa ruta que siga en la papelera y nunca reemplaza un archivo.
- Si no recuerdas la ruta, `safe-trash --list` nombra lo que sigue en la papelera: la hora (UTC) y la ruta que tenía, con lo último al final.
- No intercepta `rm`: solo se puede recuperar lo que pasa por `safe-trash`. Díselo a tu script o proceso: «usa `safe-trash <ruta>` en vez de `rm`».
- Solo acepta rutas, no opciones de `rm` como `-rf`.

Una segunda herramienta, `ownership-sweep`, ayuda a limpiar archivos antiguos que un proceso registró como desechables.

Sitio de documentación: <https://mateopinto56-go.github.io/safe-trash/>

## Instalación

Con [uv](https://docs.astral.sh/uv/), una sola orden deja `safe-trash` y `ownership-sweep` en tu PATH:

```sh
uv tool install git+https://github.com/mateopinto56-go/safe-trash
```

O desde una copia del repositorio:

```sh
git clone https://github.com/mateopinto56-go/safe-trash.git && cd safe-trash
chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

La última línea dura lo que esa terminal.

Requiere bash y Python 3.8+ (solo biblioteca estándar).

La configuración es opcional: `SAFE_TRASH_DIR` es la carpeta a la que va todo y `SAFE_TRASH_LOG`, el registro. `examples/config.example.env` trae un ejemplo con las rutas de Linux.

## Ejemplo

```sh
safe-trash build/ old.log
safe-trash --list
safe-trash --restore old.log
```

La segunda herramienta, en un proyecto tuyo:

```sh
ownership-sweep register ./myproject ./myproject/tmp --owner worker-1 --kind disposable
ownership-sweep sweep ./myproject --days 7 --json proposals.json
```

Revisa la lista de `proposals.json`. Después, aplícala:

```sh
ownership-sweep sweep ./myproject --days 7 --apply --only-list proposals.json
```

`build/`, `old.log` y `./myproject` son marcadores de tus propias rutas. `sweep` solo propone entradas desechables registradas hace más de `--days` días: justo después de `register`, `--days 7` escribe una lista vacía (`[]`) en `proposals.json` y no imprime nada. Para probarlo con algo recién registrado, usa `--days 0` en las dos órdenes `sweep`.

## Lo que hace `safe-trash`

- Mueve archivos o carpetas a la papelera en vez de borrarlos, con nombres únicos y una línea de registro por elemento. Registro por defecto: `~/safe-trash.log` en macOS, `~/.local/share/Trash/safe-trash.log` en Linux.
- En Linux escribe además un archivo `.trashinfo`. Si no se puede escribir la línea del registro o ese archivo, el elemento se queda en su sitio.
- Los enlaces simbólicos se mueven como enlaces.
- `--list` lee el registro, así que no nombra lo que llegó a la papelera de otra manera. Tampoco un elemento con un salto de línea, un tabulador o un retorno de carro en el nombre.
- Rechaza `/`, `.`, `..`, nombres vacíos, `$HOME` y cualquier carpeta que contenga `$HOME` (también con barras finales).
- La carpeta personal que el sistema tiene para tu usuario se protege igual, diga lo que diga `HOME`, y se usa si `HOME` está vacío o sin definir, como en algunas tareas programadas. Si tampoco la hay, no se mueve nada.
- Los nombres que empiezan por `-` se tratan con seguridad. Para mover un archivo que se llame `--list` o `--restore`, pon `--` delante.
- Códigos de salida: `0` se movió todo, `1` algo no se movió, `2` no diste ninguna ruta. `--list` termina con `1` si no puede leer el registro o la papelera.

## Lo que hace `ownership-sweep`

Cada proceso registra lo que crea (`disposable` o `deliverable`). El barrido solo *propone* rutas desechables antiguas dentro del proyecto; aplicar exige una lista revisada y pasa por `safe-trash`.

## Un caso real

En enero de 2015 una persona contó que, tras mover su carpeta de Steam en Linux, [Steam borró todos los archivos que eran suyos](https://github.com/ValveSoftware/steam-for-linux/issues/3671), también los del disco externo con las copias. El programa ejecutaba `rm -rf "$STEAMROOT/"*`, y con esa variable vacía la terminal lee `/*`.

Con `safe-trash "$STEAMROOT/"*` la terminal seguiría convirtiendo `/*` en todas las carpetas de la raíz. `safe-trash` se niega con la que contiene tu carpeta personal. Intentaría mover las demás, y lo que mueve queda en la papelera, con su ruta original en el registro. Es una red, no un sustituto de comprobar la variable: escribe también `"${STEAMROOT:?}/"*`, que se detiene si está vacía.

## Fallos con pérdida de datos en versiones anteriores

Son nueve. La `v0.2.1` y la `v0.2.2` todavía tienen el último, la `v0.2.0` los tres últimos y la `v0.1.1` los siete últimos. La `v0.1.0` los tiene todos menos el del registro a medias: ahí se paraba con un error. Actualiza a la `v0.2.3` o posterior.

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

- **`ownership-sweep` podía saltarse un registro que iba detrás de otro a medias.** Si el ordenador se paraba o el disco se llenaba mientras `register` escribía, el registro siguiente quedaba en la misma línea y se saltaban los dos, con un aviso. Si el que se perdía marcaba un entregable, la carpeta vieja que lo contiene podía salir propuesta, y al aplicar esa lista iba a la papelera. Ahora se lee. Si viste `skipping ledger line`, mira dentro de las carpetas de las listas que aplicaste.

- **`ownership-sweep sweep --json` podía sustituir el `.ledger`.** Si el archivo que recibía `--json` era un `.ledger/ownership.jsonl`, o un enlace a él, la lista se escribía encima y la salida era 0. Se perdían todos sus registros, también los que protegían entregables. Ahora `--json` rechaza cualquier archivo que tenga registros, se llame como se llame, con salida 2, y no escribe nada. Si te pasó, registra todo otra vez, también los entregables.

- **`safe-trash` podía llevarse tu carpeta personal si `HOME` tenía otro valor.** La `v0.1.0` y la `v0.1.1` solo miraban `HOME`. Las siguientes protegen también la carpeta personal que el sistema tiene para tu usuario, pero no con el bash 5.3.20 que Homebrew instala en macOS 15. La `v0.2.3` lo hace también con ese. En el mismo disco, solo se podía mover si tenías permiso para escribir en la carpeta que la contiene, como lo tiene root. Con la papelera en otro disco, su contenido podía irse sin ese permiso: mira en la papelera.

## Límites conocidos

- Registra una ruta cuando esté terminada: si un proceso sigue escribiendo en ella, `sweep` la conserva hasta que la registres de nuevo, y su antigüedad cuenta desde ese momento.
- Revisa el contenido de cada carpeta antes de aplicar una lista; abrirla en Finder puede añadir un `.DS_Store`, que cuenta como un cambio.
- `sweep --apply` vuelve a mirar justo antes de cada movimiento: si una ruta cambió, o se registró algo mientras tanto, la conserva.
- También conserva una ruta que se registró otra vez después de hacer la lista, salvo que hayas escrito la lista a mano con rutas sueltas.
- Conserva además las rutas de una lista hecha con la `v0.1.0` o la `v0.1.1`, que no dice cuándo se registraron.
- Si algo de la lista se conserva por estos motivos, la salida es 1. También es 1 si `safe-trash` no pudo mover algo.
- De cualquier otra ruta de la lista que no se mueve solo se avisa, con el motivo, y la salida es 0: por ejemplo, ya había cambiado antes de empezar `--apply`, no está registrada, ya no está ahí, se registró hace menos de `--days` días o algo de dentro no está en la lista.

`ownership-sweep` todavía puede llevarse algo que quieres cuando:

- ya estaba dentro de la carpeta cuando se registró como desechable: todo cuenta como registrado, lo hiciera quien lo hiciera, también si está registrado solo en el `.ledger` de un subproyecto;
- el registro del `.ledger` que lo marca como entregable o reciente está dañado: un registro dañado se salta con un aviso, los demás se usan, también los de la misma línea, y la salida sigue siendo 0. Si el daño dejó bytes que no son texto, `sweep` se para y sale con 1. Una línea que empieza por otra cosa, como una que comentaste a mano, se salta entera. Si otro de los registros anota la carpeta que lo contiene, la carpeta puede salir propuesta;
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
