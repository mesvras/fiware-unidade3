#!/bin/sh
set -eu
rm -f /tmp/observation-subscriptions-ready

url=http://orion:1026/ngsi-ld/v1/subscriptions

set --
if [ -n "${API_TENANT:-}" ]; then
    set -- -H "NGSILD-Tenant: $API_TENANT"
fi

/bin/sh /create-observation-tables.sh

while :; do
    for type in WeatherObserved WaterQualityObserved; do
        case "$type" in
            WeatherObserved) id=urn:ngsi-ld:Subscription:weatherobserved-quantumleap ;;
            WaterQualityObserved) id=urn:ngsi-ld:Subscription:waterqualityobserved-quantumleap ;;
        esac
        payload="{\"id\":\"$id\",\"type\":\"Subscription\",\"entities\":[{\"type\":\"$type\"}],\"notification\":{\"format\":\"normalized\",\"endpoint\":{\"uri\":\"http://quantumleap:8668/v2/notify\",\"accept\":\"application/json\"}}}"
        status=$(curl -sS -o /tmp/observation-subscription-response -w '%{http_code}' \
            -X POST "$url" "$@" -H 'Content-Type: application/json' -d "$payload")
        case "$status" in
            201)
                echo "Assinatura $type → QuantumLeap criada"
                ;;
            409)
                curl -fsS "$url/$id" "$@" -o /tmp/observation-subscription-existing
                if ! grep -q "$type" /tmp/observation-subscription-existing ||
                   ! grep -q 'http://quantumleap:8668/v2/notify' /tmp/observation-subscription-existing; then
                    echo "Assinatura $type existente diverge da configuração esperada" >&2
                    exit 1
                fi
                ;;
            *)
                cat /tmp/observation-subscription-response >&2
                echo "Falha ao criar assinatura $type: HTTP $status" >&2
                exit 1
                ;;
        esac
    done
    touch /tmp/observation-subscriptions-ready
    sleep 60
done
