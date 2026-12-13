from plugin_api_ecma import Ecma


class Adapter(Ecma):
    def grammar(self, module, suffix):
        return (module.language_tsx if suffix == '.tsx' else module.language_typescript)()
