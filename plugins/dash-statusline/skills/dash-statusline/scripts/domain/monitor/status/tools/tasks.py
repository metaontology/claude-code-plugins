from dataclasses import dataclass, field


@dataclass
class TasksItemData:
    tasks: list = field(default_factory=list)
