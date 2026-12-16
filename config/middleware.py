"""Middlewares propres à LineUp."""


class CloudflareRealIPMiddleware:
    """Restaure l'adresse réelle du visiteur quand le site est derrière Cloudflare.

    Cloudflare renseigne CF-Connecting-IP ; sans cela, Django ne verrait que
    l'adresse du proxy et la limitation par IP deviendrait inutile.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        real_ip = request.META.get("HTTP_CF_CONNECTING_IP")
        if real_ip:
            request.META["REMOTE_ADDR"] = real_ip.strip()
        return self.get_response(request)
