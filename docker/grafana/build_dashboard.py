"""Gera o dashboard provisionado a partir do contrato tabular da API."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
AREAS = json.loads((HERE.parent.parent / "pkg/areas.json").read_text())
DS = {"type": "yesoreyeram-infinity-datasource", "uid": "natal-api"}
BASE = "http://api:8000/internal/government"
AREA = "${area}"
PERIOD = "&fromMs=${__from}&toMs=${__to}"


def columns(*items):
    return [{"selector": key, "text": label, "type": kind} for key, label, kind in items]


def target(path, cols, root=""):
    return {"refId": "A", "datasource": DS, "type": "json", "source": "url", "parser": "backend",
            "format": "table", "url": BASE + path, "url_options": {"method": "GET"},
            "root_selector": root, "columns": cols, "filters": []}


def panel(id_, title, kind, y, h, query, description="", options=None):
    return {"id": id_, "title": title, "type": kind, "datasource": DS,
            "description": description, "gridPos": {"x": 0, "y": y, "w": 24, "h": h},
            "targets": [query], "fieldConfig": {"defaults": {}, "overrides": []}, "options": options or {}}


def row(id_, title, y):
    return {"id": id_, "title": title, "type": "row", "collapsed": False,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


HOTEL_URL = f"/hotels?area={AREA}{PERIOD}"
EVENT_URL = f"/events?area={AREA}{PERIOD}"
CURRENT = f"?area={AREA}"

hotel_daily = target(HOTEL_URL, columns(
    ("time", "time", "timestamp"), ("availableUnits", "Disponíveis", "number"),
    ("estimatedOccupiedUnits", "Ocupados (estimativa)", "number")), "$.daily")
hotel_table = target(HOTEL_URL, columns(
    ("stayDate", "Noite", "string"), ("hotel", "Hotel", "string"),
    ("totalUnits", "Quartos considerados", "number"), ("availableUnits", "Disponíveis", "number"),
    ("estimatedOccupiedUnits", "Ocupados (estimativa)", "number"),
    ("estimatedOccupancyPct", "Ocupação estimada (%)", "number")), "$.byHotel")
restaurant_table = target("/restaurants" + CURRENT, columns(
    ("restaurant", "Restaurante", "string"), ("capacity", "Capacidade", "number"),
    ("occupancy", "Ocupação atual", "number"), ("occupancyPct", "Ocupação (%)", "number"),
    ("availabilityLevel", "Disponibilidade", "string"),
    ("observedAt", "Última atualização", "string")))
event_table = target(EVENT_URL, columns(
    ("startDate", "Início", "timestamp"), ("endDate", "Fim", "timestamp"),
    ("event", "Evento", "string"), ("category", "Categoria", "string"),
    ("eventStatus", "Situação", "string")))
bathing_map = target("/bathing" + CURRENT, columns(
    ("beach", "Praia", "string"), ("latitude", "latitude", "number"),
    ("longitude", "longitude", "number"), ("status", "Estado", "string"),
    ("basis", "Base", "string"), ("lastObservation", "Última observação", "string"),
    ("estimatedRiskLevel", "Risco estimado", "string"), ("statusCode", "Código do estado", "number")))

panels = [
    row(1, "Hotéis · período selecionado", 0),
    panel(2, "Disponibilidade e ocupação estimada por noite", "timeseries", 1, 8, hotel_daily,
          "A ocupação é estimada por total de quartos menos unidades disponíveis. Noites sem disponibilidade informada são omitidas.",
          {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}),
    panel(3, "Detalhe por hotel e noite", "table", 9, 8, hotel_table),
    row(4, "Restaurantes · estado atual", 17),
    panel(5, "Ocupação e disponibilidade dos restaurantes", "table", 18, 9, restaurant_table,
          "Valores correntes; o filtro de período não se aplica a este painel."),
    row(6, "Agenda de eventos · período selecionado", 27),
    panel(7, "Eventos na janela", "table", 28, 9, event_table,
          "Eventos sobrepostos ao período, sem cancelamentos ou restrições de banho."),
    row(8, "Balneabilidade · estado atual", 37),
    panel(9, "Estado por praia", "geomap", 38, 13, bathing_map,
          "A data é a coleta do laudo ou a medição de água usada na estimativa. O filtro de período não se aplica ao mapa.",
          {"view": {"id": "coords", "lat": -5.82, "lon": -35.19, "zoom": 10},
           "basemap": {"type": "osm-standard", "name": "OpenStreetMap", "config": {}},
           "controls": {"showZoom": True, "mouseWheelZoom": True, "showAttribution": True},
           "tooltip": {"mode": "details"},
           "layers": [{"type": "markers", "name": "Praias", "filterData": {"id": "byRefId", "options": "A"},
                       "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"},
                       "tooltip": True, "config": {"showLegend": True,
                       "style": {"color": {"field": "Código do estado", "fixed": "green"},
                                 "opacity": 0.9, "size": {"fixed": 12},
                                 "symbol": {"mode": "fixed", "fixed": "img/icons/marker/circle.svg"}}}}]})
]
panels[-1]["fieldConfig"]["defaults"] = {
    "color": {"mode": "thresholds"},
    "thresholds": {"mode": "absolute", "steps": [
        {"color": "green", "value": None}, {"color": "yellow", "value": 1},
        {"color": "red", "value": 2}, {"color": "gray", "value": 3}]}}

area_options = [{"text": "Todas", "value": "all", "selected": True}]
area_options.extend({"text": area["name"], "value": area["key"], "selected": False} for area in AREAS)
dashboard = {
    "uid": "natal-government", "title": "Painel do governo · Natal", "tags": ["natal", "governo"],
    "schemaVersion": 41, "version": 1, "timezone": "America/Fortaleza", "refresh": "5m",
    "time": {"from": "now", "to": "now+30d"}, "timepicker": {"refresh_intervals": ["1m", "5m", "15m"]},
    "templating": {"list": [{"name": "area", "label": "Área", "type": "custom",
                              "query": ",".join(f"{option['text']} : {option['value']}" for option in area_options),
                              "current": {"text": "Todas", "value": "all"}, "options": area_options,
                              "multi": False, "includeAll": False}]},
    "links": [{"type": "link", "title": "Análise histórica com IA", "url": "/d/natal-analysis",
               "icon": "external link", "targetBlank": False, "includeVars": False, "keepTime": False}],
    "panels": panels,
}


analysis_body = json.dumps({"pointId": "${point}", "start": "${__from:date:iso}",
                            "end": "${__to:date:iso}", "question": "${question}"})
analysis_query = {"refId": "A", "datasource": DS, "type": "json", "source": "url", "parser": "backend",
                  "format": "table", "url": "http://api:8000/v1/analysis?format=table",
                  "url_options": {"method": "POST", "body_type": "raw",
                                  "body_content_type": "application/json", "data": analysis_body},
                  "root_selector": "$", "columns": columns(
                      ("section", "Tipo", "string"), ("text", "Análise", "string"),
                      ("evidenceIds", "IDs das medições", "string"),
                      ("generatedAt", "Gerado em", "timestamp")), "filters": []}
analysis_dashboard = {
    "uid": "natal-analysis", "title": "Análise histórica com IA · Natal", "tags": ["natal", "governo", "ia"],
    "description": "Interpretação assistida das medições históricas; não é laudo oficial.",
    "schemaVersion": 41, "version": 1, "timezone": "America/Fortaleza", "refresh": "",
    "time": {"from": "now-12h", "to": "now"},
    "templating": {"list": [
        {"name": "point", "label": "ID do ponto de coleta", "type": "textbox",
         "query": "sim-coleta-praia-do-coqueiral-01",
         "current": {"text": "sim-coleta-praia-do-coqueiral-01", "value": "sim-coleta-praia-do-coqueiral-01"}},
        {"name": "question", "label": "Análise", "type": "custom", "query": "Tendência : trend,Picos e quedas : anomaly,Comparação : compare",
         "current": {"text": "Tendência", "value": "trend"},
         "options": [{"text": "Tendência", "value": "trend", "selected": True},
                     {"text": "Picos e quedas", "value": "anomaly", "selected": False},
                     {"text": "Comparação", "value": "compare", "selected": False}],
         "multi": False, "includeAll": False}]},
    "links": [{"type": "link", "title": "Voltar ao painel do governo", "url": "/d/natal-government",
               "icon": "external link", "targetBlank": False, "includeVars": False, "keepTime": False}],
    "panels": [
        {"id": 1, "title": "Como usar", "type": "text", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 3},
         "options": {"mode": "markdown", "content": "Escolha o **ID do ponto de coleta**, a **análise** e um período histórico de até **90 dias**. O painel consulta a OpenAI ao abrir ou alterar os filtros; o botão de atualizar consulta novamente. A atualização automática está desligada. Os achados citam IDs de medições; esta análise não é laudo oficial."}},
        panel(2, "Resultado e evidências", "table", 3, 12, analysis_query,
              "Uma requisição à API por atualização. As ressalvas aparecem após os achados.",
              {"showHeader": True})
    ],
}

if __name__ == "__main__":
    for name, model in (("government", dashboard), ("analysis", analysis_dashboard)):
        output = HERE / f"dashboards/{name}.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n")
