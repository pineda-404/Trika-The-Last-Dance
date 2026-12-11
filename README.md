# Trika: El último baile

Juego arcade 2D de acción y supervivencia hecho en Pygame inspirado en *Brotato* y *Vampire Survivors*.
La historia consiste en una línea paralela en donde Diego ha jalado tres veces el curso de Computación Gráfica (el autor toca madera mientras escribe estas lineas) y vuelve de sus vacaciones de un año para poder afrontar su última oportunidad de pasar el curso o irse para siempre de la UNI.

## Integrantes

- Diego Pineda Garcia
- Ivan Urbano Nieves

## En qué consiste
- Sobrevive a oleadas de enemigos universitarios en una arena 2D
- Recoge tokens de ChatGPT, Gemini y Claude para subir de nivel y elegir mejoras, además de café para curarte y el **Modo God**
- Derrota a las tres versiones pasadas de Diego para poder convertirte en el **Tigre** de Computación Gráfica y así poder vencer al **Profesor** y pasar el curso.

## Controles
- `W A S D` o flechas: moverse
- `1`, `2`, `3`: elegir mejora al subir de nivel
- `Esc`: pausar / volver al inicio
- Clic izquierdo: navegar en los menús

## Ejecución local

Requiere **Python 3.11+**.

### Linux
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 main.py
```

### macOS
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 main.py
```

### Windows
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Personajes y enemigos

<table>
  <tr>
    <td align="center">
      <img src="assets/characters/diego.png" width="88" alt="Diego"><br>
      <sub><b>Diego</b></sub>
    </td>
    <td align="center">
      <img src="assets/characters/diego_tigre_humanoide.png" width="88" alt="Diego Tigre"><br>
      <sub><b>Diego Tigre</b></sub>
    </td>
    <td align="center">
      <img src="assets/characters/tu1.png" width="88" alt="Diego el Vago"><br>
      <sub><b>Diego Vago</b></sub>
    </td>
    <td align="center">
      <img src="assets/characters/tu2.png" width="88" alt="Diego el Faltón"><br>
      <sub><b>Diego Faltón</b></sub>
    </td>
    <td align="center">
      <img src="assets/characters/tu3.png" width="88" alt="Diego el Chambeador"><br>
      <sub><b>Diego Chambeador</b></sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="assets/enemies/profesor_final_base_v2.png" width="88" alt="Profesor Segunda Fase"><br>
      <sub><b>Profesor Final</b></sub>
    </td>
    <td align="center">
      <img src="assets/enemies/profesor.png" width="88" alt="Profesor"><br>
      <sub><b>Profesor</b></sub>
    </td>
    <td align="center">
      <img src="assets/enemies/examen.png" width="88" alt="Examen"><br>
      <sub><b>Examen</b></sub>
    </td>
    <td align="center">
      <img src="assets/enemies/sin_tokens.png" width="88" alt="Sin Tokens"><br>
      <sub><b>PC sin Tokens</b></sub>
    </td>
    <td align="center">
      <img src="assets/enemies/deadline.png" width="88" alt="Deadline"><br>
      <sub><b>Deadline</b></sub>
    </td>
  </tr>
</table>
