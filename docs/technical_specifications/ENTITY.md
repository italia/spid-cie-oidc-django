# OIDC Federation 1.0 Entity

A Federation Entity is a service that meets the minimum requirements to integrate into OIDC Federation 1.0. This can be of the following types:

- Trust Anchor or Intermediary
- Relying Party
- Provider

### Endpoints

All the endpoints are configured in the `urls.py` file of the project folder.

#### entity configuration

It's an endpoint that by default corresponds to this webpath: __.well-known/openid-federation__.
This provides the Entity Configuration in signed JWT format.
This endpoint MUST be available for __trust anchors__, __providers__ and __relying parties__.

You can manage additional custom paths for your descendants if you publish the Entity Configuration on their behalf.

`?format=json` will release a json for debug purpose. A prefix can be configured in global settings file with parameter `OIDC_PREFIX`.

Examples of requests to this endpoint are:

- `http://127.0.0.1:8000/.well-known/openid-federation?format=json`
- `http://127.0.0.1:8000/.well-known/openid-federation`


### API

See [The Entity API documentation](../FEDERATION_ENTITY_API.md).

### Settings

`is_fetchable_federation_url` decides whether a federation URL may be fetched from an authorization request whose signature is not verified yet.

- `OIDCFED_FETCH_PRIVATE_NETS`, default `False`. Read from the project settings. When it is omitted, the default applies.
- `OIDCFED_FETCH_LOOPBACK`, default `False`. Read from the project settings. When it is omitted, the default applies. The example `settingslocal.py.example` files set it to `True` so the local demos on `127.0.0.1` can complete discovery; keep it `False` in production.

When both are `False`, a URL is fetchable only if every resolved address is a public IP.

When `OIDCFED_FETCH_PRIVATE_NETS` is `True`, a URL is also fetchable when every resolved address belongs to `10.0.0.0/8`, `172.16.0.0/12` or `192.168.0.0/16`.

When `OIDCFED_FETCH_LOOPBACK` is `True`, a URL is also fetchable when every resolved address is loopback (`127.0.0.0/8`, `::1`).

Link-local addresses stay refused in all cases. This includes `169.254.169.254`.

An unknown RP is discovered during the authorization request when this check is true. A stored `TrustChain` is not required. The trust chain to a configured trust anchor is what admits the RP. See [Unknown RP discovery](../UNKNOWN_RP_DISCOVERY.md).

Example
````
OIDCFED_FETCH_PRIVATE_NETS = False
OIDCFED_FETCH_LOOPBACK = False
````
