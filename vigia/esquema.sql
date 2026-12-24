-- Se ejecuta en cada arranque: solo crea lo que falta.

CREATE TABLE IF NOT EXISTS monitores (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre          text NOT NULL UNIQUE,
    url             text NOT NULL,
    cada            interval NOT NULL,
    activo          boolean NOT NULL DEFAULT true,
    proximo         timestamptz NOT NULL DEFAULT now(),
    fallos_seguidos integer NOT NULL DEFAULT 0,
    fallando_desde  timestamptz
);

CREATE TABLE IF NOT EXISTS chequeos (
    monitor_id  integer NOT NULL REFERENCES monitores (id) ON DELETE CASCADE,
    fecha       timestamptz NOT NULL,
    ok          boolean NOT NULL,
    latencia_ms integer,          -- vacío si no respondió bien
    motivo      text              -- vacío si fue bien
);
CREATE INDEX IF NOT EXISTS chequeos_monitor_fecha ON chequeos (monitor_id, fecha DESC);

CREATE TABLE IF NOT EXISTS caidas (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monitor_id integer NOT NULL REFERENCES monitores (id) ON DELETE CASCADE,
    inicio     timestamptz NOT NULL,
    fin        timestamptz,
    motivo     text NOT NULL
);
-- La base garantiza que un monitor no tenga dos caídas abiertas a la vez.
CREATE UNIQUE INDEX IF NOT EXISTS una_caida_abierta ON caidas (monitor_id) WHERE fin IS NULL;

-- Buzón de salida: el aviso se guarda en la misma transacción que la caída y se envía
-- después. Si el programa se cierra entre medias, sigue aquí al volver a arrancar.
CREATE TABLE IF NOT EXISTS avisos (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    caida_id        integer NOT NULL REFERENCES caidas (id) ON DELETE CASCADE,
    tipo            text NOT NULL CHECK (tipo IN ('caida', 'recuperacion')),
    proximo_intento timestamptz NOT NULL DEFAULT now(),
    intentos        integer NOT NULL DEFAULT 0,
    entregado       timestamptz,
    error           text,
    UNIQUE (caida_id, tipo)
);
CREATE INDEX IF NOT EXISTS avisos_pendientes ON avisos (proximo_intento) WHERE entregado IS NULL;
