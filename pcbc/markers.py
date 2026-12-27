STAGE_ORDER = ("design", "placement", "routing")


def _mark(stage):
    def decorator(fn):
        fn._pcbc_stage = stage
        return fn
    return decorator


design = _mark("design")
placement = _mark("placement")
routing = _mark("routing")
