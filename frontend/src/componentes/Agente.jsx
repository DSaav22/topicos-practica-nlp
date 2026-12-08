import { useState } from 'react'
import { api } from '../api'

const EJEMPLOS = [
  'LAB 4 cromatografia',
  'soluciones',
  'hola',
  'cuál es la capital de Francia',
]

const RUTAS = {
  responder: 'Respuesta con el clasificador',
  pedir_confirmacion: 'Pide confirmación',
  pedir_dato: 'Pide el título',
  fuera_de_alcance: 'Fuera de alcance',
  fallo_servicio: 'Fallo del servicio',
  fallo_lenguaje: 'El modelo de lenguaje no respondió',
  decision_invalida: 'Decisión no válida',
}

const pct = (p) => `${(p * 100).toFixed(1)} %`

function claseRuta(ruta) {
  if (ruta === 'fallo_servicio' || ruta === 'fallo_lenguaje' || ruta === 'decision_invalida') return 'insignia mal'
  if (ruta === 'pedir_confirmacion' || ruta === 'pedir_dato' || ruta === 'fuera_de_alcance') return 'insignia aviso'
  return 'insignia'
}

export default function Agente() {
  const [texto, setTexto] = useState('')
  const [simularFallo, setSimularFallo] = useState(false)
  const [salida, setSalida] = useState(null)
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(false)

  async function consultar(pedido) {
    const limpio = (pedido ?? texto).trim()
    if (!limpio) return
    setTexto(limpio)
    setCargando(true)
    setError('')
    setSalida(null)
    try {
      setSalida(await api.agente(limpio, simularFallo))
    } catch (e) {
      setError(e.message)
    } finally {
      setCargando(false)
    }
  }

  const herramienta = salida?.registro?.herramientas?.[0]
  const resultado = herramienta?.resultado

  return (
    <main className="rejilla">
      <section className="tarjeta ancho">
        <h2>Agente</h2>
        <p className="nota">
          El modelo de lenguaje elige la ruta. La práctica y los reactivos salen del clasificador del primer parcial.
          Si el clasificador marca que hay que confirmar, el agente pide que usted elija y no cierra una sola práctica.
        </p>
        <form
          className="entrada"
          onSubmit={(e) => {
            e.preventDefault()
            consultar(texto)
          }}
        >
          <label htmlFor="pedido">Escriba como lo haría el auxiliar</label>
          <textarea
            id="pedido"
            className="pedido"
            value={texto}
            maxLength={500}
            placeholder="ej. LAB 4 cromatografia"
            onChange={(e) => setTexto(e.target.value)}
          />
          <div className="fila">
            <button type="submit" disabled={!texto.trim() || cargando}>
              {cargando ? 'Consultando…' : 'Consultar'}
            </button>
          </div>
          <label className="chequeo">
            <input type="checkbox" checked={simularFallo} onChange={(e) => setSimularFallo(e.target.checked)} />
            Simular caída del servicio de predicción, si la ruta llega a clasificar
          </label>
          <div className="ejemplos">
            {EJEMPLOS.map((ejemplo) => (
              <button type="button" key={ejemplo} className="chip" disabled={cargando} onClick={() => consultar(ejemplo)}>
                {ejemplo}
              </button>
            ))}
          </div>
        </form>
      </section>

      {error && <section className="tarjeta error">{error}</section>}

      {salida && (
        <section className="tarjeta">
          <h2>Respuesta</h2>
          <p className={claseRuta(salida.ruta)}>{RUTAS[salida.ruta] ?? salida.ruta}</p>
          <p>{salida.respuesta}</p>
          {herramienta?.error && <p className="aviso">Herramienta predecir: {herramienta.error}</p>}
          {resultado && (
            <div className="reactivos">
              <h3>{resultado.confirmar ? 'Sin cerrar una práctica' : resultado.practica}</h3>
              <p className="prob">
                {resultado.confirmar
                  ? 'El clasificador dejó estas alternativas:'
                  : pct(resultado.probabilidad)}
              </p>
              {resultado.confirmar && (
                <ul className="alternativas">
                  {(resultado.alternativas ?? []).map((a) => (
                    <li key={a.practica}>
                      <span className="nombre">{a.practica}</span>
                      <div className="barra">
                        <span style={{ width: pct(a.probabilidad) }} />
                      </div>
                      <span className="valor">{pct(a.probabilidad)}</span>
                    </li>
                  ))}
                </ul>
              )}
              {!resultado.confirmar && (
                <ul className="alternativas">
                  {(resultado.reactivos_sugeridos ?? []).map((r) => (
                    <li key={r.reactivo}>
                      <span className="nombre">{r.reactivo}</span>
                      <div className="barra verde">
                        <span style={{ width: pct(r.proporcion) }} />
                      </div>
                      <span className="valor">{pct(r.proporcion)}</span>
                    </li>
                  ))}
                </ul>
              )}
              {!resultado.confirmar && resultado.nota_reactivos && <p className="nota">{resultado.nota_reactivos}</p>}
            </div>
          )}
        </section>
      )}

      {salida && (
        <section className="tarjeta">
          <h2>Registro de la ejecución</h2>
          <h3>Decisiones del enrutador</h3>
          <ul className="pasos">
            {salida.registro.decisiones.map((d) => (
              <li key={d.paso}>
                <strong>{d.paso}</strong>
                ruta: {d.ruta ?? '—'}
                {d.ruta_modelo !== undefined && ` · el modelo dijo: ${d.ruta_modelo ?? '—'}`}
                {d.ajuste && <span className="nota"> {d.ajuste}</span>}
              </li>
            ))}
          </ul>
          <h3>Herramientas</h3>
          {salida.registro.herramientas.length === 0 && <p className="nota">No se llamó a ninguna herramienta.</p>}
          {salida.registro.herramientas.map((h) => (
            <p key={h.nombre}>
              {h.nombre}({h.argumentos.texto}, top_k={h.argumentos.top_k})
              {h.error ? ` · error: ${h.error}` : ` · práctica: ${h.resultado?.practica}`}
            </p>
          ))}
          {salida.registro.errores.length > 0 && (
            <>
              <h3>Errores</h3>
              <ul>
                {salida.registro.errores.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </main>
  )
}
