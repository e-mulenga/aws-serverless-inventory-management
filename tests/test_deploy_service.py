import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("deploy_service", ROOT / "scripts" / "deploy_service.py")
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)

TASK_DEF = {
    "taskDefinitionArn": "arn:old:1", "revision": 1, "status": "ACTIVE", "registeredAt": "x", "registeredBy": "y",
    "requiresAttributes": [], "compatibilities": ["FARGATE"],
    "family": "svc", "cpu": "256", "memory": "512",
    "containerDefinitions": [{"name": "app", "image": "repo:old"}, {"name": "sidecar", "image": "side:1"}],
}


class FakeEcs:
    def __init__(self, states, desired=1, image="repo:old"):
        self.states = list(states)
        self.desired = desired
        self.updates = []
        self.registered = []
        self.td = dict(TASK_DEF, containerDefinitions=[{"name": "app", "image": image}])

    def describe_services(self, cluster, services):
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"services": [{"taskDefinition": "arn:old:1", "desiredCount": self.desired,
                              "deployments": [{"status": "PRIMARY", "rolloutState": state}]}]}

    def describe_task_definition(self, taskDefinition):
        return {"taskDefinition": self.td}

    def register_task_definition(self, **kw):
        self.registered.append(kw)
        return {"taskDefinition": {"taskDefinitionArn": "arn:new:2"}}

    def update_service(self, **kw):
        self.updates.append(kw)
        return {}


def run(fake, **kw):
    clock = iter(range(0, 10000, 5))
    return ds.deploy(fake, "c", "s", "app", "repo:new", sleep=lambda s: None, clock=lambda: next(clock),
                     log=lambda m: None, **kw)


class RenderTests(unittest.TestCase):
    def test_strips_read_only_fields_and_sets_image(self):
        new = ds.render_task_definition(TASK_DEF, "app", "repo:new")
        for f in ds.READ_ONLY_FIELDS:
            self.assertNotIn(f, new)
        self.assertEqual(new["containerDefinitions"][0]["image"], "repo:new")
        self.assertEqual(new["containerDefinitions"][1]["image"], "side:1")
        self.assertEqual(TASK_DEF["containerDefinitions"][0]["image"], "repo:old")

    def test_unknown_container(self):
        with self.assertRaises(ValueError):
            ds.render_task_definition(TASK_DEF, "missing", "x")


class DeployTests(unittest.TestCase):
    def test_success(self):
        fake = FakeEcs(["IN_PROGRESS", "COMPLETED"])
        self.assertEqual(run(fake), 0)
        self.assertEqual(len(fake.updates), 1)
        self.assertEqual(fake.updates[0]["taskDefinition"], "arn:new:2")
        self.assertNotIn("desiredCount", fake.updates[0])

    def test_failure_restores_previous(self):
        fake = FakeEcs(["IN_PROGRESS", "FAILED"])
        self.assertEqual(run(fake), 1)
        self.assertEqual(fake.updates[-1]["taskDefinition"], "arn:old:1")

    def test_timeout_restores_previous(self):
        fake = FakeEcs(["IN_PROGRESS"])
        self.assertEqual(run(fake, timeout_s=30), 1)
        self.assertEqual(fake.updates[-1]["taskDefinition"], "arn:old:1")

    def test_first_deploy_sets_desired_count(self):
        fake = FakeEcs(["COMPLETED"], desired=0)
        self.assertEqual(run(fake, desired_count=2), 0)
        self.assertEqual(fake.updates[0]["desiredCount"], 2)

    def test_same_image_is_a_noop(self):
        fake = FakeEcs(["COMPLETED"], image="repo:new")
        self.assertEqual(run(fake), 0)
        self.assertEqual(fake.updates, [])
        self.assertEqual(fake.registered, [])


if __name__ == "__main__":
    unittest.main()
