ARG GRAFANA_VERSION=12.2.5
FROM grafana/grafana:${GRAFANA_VERSION}
USER root
RUN mkdir -p /opt/grafana-plugins && grafana cli --pluginsDir /opt/grafana-plugins plugins install yesoreyeram-infinity-datasource 4.1.8 && chown -R 472:0 /opt/grafana-plugins
USER 472
