"""Keep operational diagnostics independent of uploaded data and URL secrets"""

from logging import Formatter


class RequestLogFormatter(Formatter):
    """Describe the failing route and code location without formatting user input"""

    def format(self, record):
        request = getattr(record, "request", None)
        match = getattr(request, "resolver_match", None)
        route = getattr(match, "view_name", None) or "unresolved"
        status = getattr(record, "status_code", None) or "unknown"
        fields = [record.levelname, record.name, route, str(status)]
        if record.exc_info and record.exc_info[0]:
            fields.append(record.exc_info[0].__name__)
            trace = record.exc_info[2]
            while trace is not None:
                module = trace.tb_frame.f_globals.get("__name__", "")
                if module.startswith(("apps.", "config.")):
                    fields.append(f"{module}.{trace.tb_frame.f_code.co_name}:{trace.tb_lineno}")
                trace = trace.tb_next
        return " ".join(fields)
