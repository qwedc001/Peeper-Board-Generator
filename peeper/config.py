import json
import os


class Configs:
    def __init__(self, configs_path: str):
        self.work_dir = os.path.join(os.path.dirname(__file__), '..')
        with open(configs_path, 'r', encoding='utf-8') as config_file:
            self.json_configs = json.loads(config_file.read())
        self.configs = []
        for config in self.json_configs:
            self.configs.append(Config(self.work_dir, config))

    def get_configs(self):
        return self.configs


class Config:
    def __init__(self, work_dir: str, json_cfg: dict):
        self.work_dir = work_dir
        self.jsonCfg = json_cfg
        self.jsonCfg.setdefault('show_unrated', True)
        if 'url' in self.jsonCfg and not self.jsonCfg['url'].endswith('/'):
            self.jsonCfg['url'] = self.jsonCfg['url'] + '/'

    def get_config(self):
        return self.jsonCfg

    def set_config(self, key, value):
        self.jsonCfg[key] = value

    @property
    def handler(self):
        return self.jsonCfg['handler']
