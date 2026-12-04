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
    "panels": panels,
}

if __name__ == "__main__":
    output = HERE / "dashboards/government.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
