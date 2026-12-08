#!/bin/sh
# Cria as tabelas de medições do QuantumLeap com colunas DOUBLE.
set -eu

tenant=$(printf '%s' "${API_TENANT:-}" | tr '[:upper:]' '[:lower:]')

sql() {
    status=$(curl -sS -o /tmp/crate-response -w '%{http_code}' -X POST http://crate:4200/_sql \
        -H 'Content-Type: application/json' -d "$1")
    if [ "$status" != 200 ]; then
        cat /tmp/crate-response >&2
        echo "Falha no CrateDB: HTTP $status" >&2
        exit 1
    fi
}

sql '{"stmt":"create table if not exists md_ets_metadata (table_name string primary key, entity_attrs object) with (number_of_replicas = '\''2-all'\'', column_policy = '\''dynamic'\'')"}'

# create_table <tipo> <atributo numérico>...
create_table() {
    name="et$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
    shift
    if [ -n "$tenant" ]; then
        schema="mt$tenant"
        table="\\\"$schema\\\".\\\"$name\\\""
    else
        schema=doc
        table="\\\"$name\\\""
    fi

    columns=""
    metadata=""
    for attr in "$@"; do
        column=$(printf '%s' "$attr" | tr '[:upper:]' '[:lower:]')
        columns="$columns, \\\"$column\\\" double precision"
        metadata="$metadata,\"$column\":[\"$attr\",\"Number\"]"
    done

    sql "{\"stmt\":\"create table if not exists $table (entity_id text, entity_type text, time_index timestamptz, fiware_servicepath text, __original_ngsi_entity__ object, instanceid text, location geo_shape, location_centroid geo_point, refpointofinterest text, dataowner text, source text, dateobserved timestamptz$columns) with (number_of_replicas = '2-all', column_policy = 'strict')\"}"

    sql "{\"stmt\":\"insert into md_ets_metadata (table_name, entity_attrs) values (?, ?) on conflict (table_name) do nothing\",\"args\":[\"$table\",{\"entity_id\":[\"id\",\"Text\"],\"entity_type\":[\"type\",\"Text\"],\"time_index\":[\"time_index\",\"DateTime\"],\"location\":[\"location\",\"geo:json\"],\"location_centroid\":[\"location_centroid\",\"geo:point\"],\"refpointofinterest\":[\"refPointOfInterest\",\"Relationship\"],\"dataowner\":[\"dataOwner\",\"Text\"],\"source\":[\"source\",\"Text\"],\"dateobserved\":[\"dateObserved\",\"DateTime\"]$metadata}]}"

    sql "{\"stmt\":\"select column_name from information_schema.columns where table_schema = '$schema' and table_name = '$name' and data_type in ('bigint', 'real')\"}"
    if ! grep -q '"rowcount":0[,}]' /tmp/crate-response; then
        echo "AVISO: $schema.$name tem colunas que truncam ou arredondam medições; veja a migração em docker/README.md" >&2
    fi
}

create_table WeatherObserved precipitation precipitationIntervalMinutes temperature relativeHumidity
create_table WaterQualityObserved turbidity salinity temperature pH O2
