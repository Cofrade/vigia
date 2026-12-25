<img src="docs/cabecera.webp" width="100%" alt="Un cielo de noche dibujado con letras, con una constelación en forma de ojo. Cada servicio es una estrella. La de Pagos se pone roja, cae como una estrella fugaz y al final vuelve a su sitio.">

# Vigía

[![Pruebas](https://github.com/Cofrade/vigia/actions/workflows/pruebas.yml/badge.svg)](https://github.com/Cofrade/vigia/actions/workflows/pruebas.yml)

Monitor de APIs. Comprueba servicios cada pocos segundos, guarda sus latencias y avisa por webhook cuando uno se cae y cuando se recupera.

![Se rompe el servicio de pagos, el panel lo marca como caído, se arregla y vuelve a funcionar](docs/demo.gif)

## Cómo probarlo

Solo hace falta Docker:

```bash
git clone https://github.com/Cofrade/vigia.git
cd vigia
docker compose -f compose.demo.yaml up --build
```

Abre http://localhost:8090. Vienen tres servicios de mentira, con un día de datos inventados para que las gráficas no empiecen vacías. Rompe uno y mira qué pasa:

```bash
curl -X POST http://localhost:9000/romper      # tumba Pagos
curl http://localhost:9000/avisos              # los avisos que ha recibido el webhook
curl -X POST http://localhost:9000/arreglar    # lo levanta
```

Cuando acabes, `docker compose -f compose.demo.yaml down -v` para la demo y borra sus datos.

## Vigilar tus servicios

Añádelos a [`vigia.toml`](vigia.toml), que solo trae uno de ejemplo:

```toml
[avisos]
webhook = "https://ejemplo.es/avisos"

[[monitor]]
nombre = "Tienda"
url = "https://tienda.ejemplo.es/salud"
cada = 30              # segundos entre chequeos
tiempo_max = 5         # segundos; si tarda más, es un fallo
lento = 1500           # milisegundos; una respuesta más lenta es un fallo
contiene = "ok"        # texto que tiene que aparecer
fallos = 2             # fallos seguidos para darlo por caído
```

Y arranca Vigía en http://localhost:8080. Repite la orden cada vez que cambies el archivo:

```bash
docker compose up --build --wait
```

Si no arranca, `docker compose logs vigia` dice por qué. La demo no estorba: tiene su puerto y su base de datos.

## Qué llega al webhook

Si la dirección es de **Discord** o de **Slack**, un mensaje para leer. Cada uno ve la hora de su país:

> 🔴 **Pagos** se ha caído (23:26)<br>
> Código 503 en vez de 200<br>
> http://demo:9000/pagos

> 🟢 **Pagos** vuelve a funcionar<br>
> Ha estado caído 25 s

Esa dirección es una contraseña: con ella, cualquiera puede escribir en tu canal. No la pongas en `vigia.toml`, que va a Git, sino en un archivo `.env`, que no se sube:

```bash
WEBHOOK_URL=https://discord.com/api/webhooks/...
```

La demo también la usa: arráncala de nuevo, rompe Pagos y verás llegar el aviso a tu canal.

A cualquier otra dirección, y a los flujos de Slack, un `POST` con un JSON. Este es el de una caída en la demo:

```json
{
  "id": 5,
  "tipo": "caida",
  "servicio": "Pagos",
  "url": "http://demo:9000/pagos",
  "motivo": "Código 503 en vez de 200",
  "inicio": "2026-12-24T22:26:56.728781+00:00"
}
```

Cuando el servicio vuelve, llega otro con la hora y los segundos que ha estado caído:

```json
{
  "id": 6,
  "tipo": "recuperacion",
  "servicio": "Pagos",
  "url": "http://demo:9000/pagos",
  "motivo": "Código 503 en vez de 200",
  "inicio": "2026-12-24T22:26:56.728781+00:00",
  "fin": "2026-12-24T22:27:21.810654+00:00",
  "segundos_caido": 25
}
```

Las horas van en UTC. Responde con un código 2xx para darlo por recibido; si no, Vigía lo vuelve a intentar. Por eso un aviso puede llegar repetido: para descartarlo, mira si ya tienes ese `id`.

Con `WEBHOOK_SECRETO`, cada aviso va firmado en la cabecera `X-Vigia-Firma` (HMAC-SHA256).

## Cómo está hecho

```mermaid
flowchart LR
    P[Planificador] -->|cola con tope| C[20 chequeos<br>a la vez]
    C -->|resultado, caída y aviso<br>en una transacción| D[(PostgreSQL)]
    D --> E[Avisador<br>con reintentos] --> W[Webhook]
    D --> A[API<br>FastAPI] --> R[Panel<br>React]
```

| Archivo | Contenido |
|---|---|
| `vigia/motor.py` | Las tareas de fondo: planificar, comprobar, avisar y purgar |
| `vigia/comprobador.py` | Una petición y su resultado |
| `vigia/estado.py` | Cuándo empieza y cuándo acaba una caída |
| `vigia/avisos.py` | La entrega por webhook |
| `vigia/consultas.py` | El SQL del panel: P95, disponibilidad y serie de 24 horas |
| `panel/` | El panel en React y sus pruebas |

## Decisiones

- **Un aviso no se pierde porque se cierre el programa.** Se guarda en la misma transacción que la caída y se envía después, con reintentos cada vez más espaciados. Lo probé matando el proceso con el webhook apagado: al volver, llegaron todos y en orden. A cambio, uno puede llegar repetido, por eso cada aviso lleva un `id`.
- **La cola tiene tope.** El planificador solo toma los chequeos que caben. Si los servicios van lentos, los chequeos se retrasan en vez de llenar la memoria.
- **Se pueden arrancar varias copias.** Cada una toma monitores distintos con `FOR UPDATE SKIP LOCKED`, y un índice único impide que haya dos caídas abiertas del mismo servicio.
- **El tiempo máximo es para la petición entera.** El de `httpx` es por operación: un servidor que mande un byte por segundo no lo agotaría nunca.
- **Un fallo suelto no es una caída.** Hacen falta varios seguidos, pero la caída cuenta desde el primero. Si Vigía se para entre medias y se salta varios chequeos, ya no son seguidos: de ese rato no sabe nada y empieza a contar de nuevo.
- **La disponibilidad mide tiempo caído, no chequeos fallidos.** Así no depende de cada cuánto se comprueba. El rato que Vigía ha estado parada no cuenta ni a favor ni en contra: de ese tiempo no sabe nada. Los errores tampoco entran en el P95: un 503 instantáneo lo mejoraría.
- **La web no puede modificar nada.** Los servicios se definen en un archivo que se revisa en Git, así que no hace falta usuario ni contraseña para proteger un formulario que no existe.

## Pruebas

Las de Python usan un PostgreSQL y servidores HTTP reales: respuestas gota a gota, dos copias a la vez, la base caída un momento, avisos que fallan. Las del navegador rompen el servicio de prueba y esperan a verlo en el panel, en ordenador y en móvil. GitHub Actions las pasa todas en cada cambio.

## Límites

- Vigila desde un solo sitio: si se cae su propia conexión, dará todo por caído.
- Da por hecho que ha estado parada si un chequeo llega con más de cinco minutos de retraso. Si se baja `cada` en más de cinco minutos, o si cientos de servicios dejan de responder a la vez, la disponibilidad de las 24 horas siguientes puede no ser exacta.
- Solo hace peticiones `GET`, sin cabeceras propias ni contraseñas.
- El panel no tiene acceso con usuario. Enseña las direcciones vigiladas, así que no lo publiques en internet tal cual.
- Solo avisa por webhook, no por correo. Si el webhook no responde en 10 intentos, repartidos en unos 45 minutos, deja de insistir y el panel lo enseña como pendiente.
