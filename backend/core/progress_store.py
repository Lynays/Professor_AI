import queue
import threading

# 用一个特殊哨兵对象标记"这个任务的事件流已经结束"
DONE = object()


class ProgressStore:
    """
    极简的内存进度存储。
    每个 task_id 对应一个 Queue，后台线程往里 push 进度事件，
    SSE 接口从里面读出来推给前端。

    注意：这是内存存储，重启后端会丢失所有正在进行的任务进度。
    如果以后要支持多进程部署，需要换成 Redis 之类的外部存储。
    """

    _queues: dict[str, "queue.Queue"] = {}
    _lock = threading.Lock()

    @classmethod
    def create(cls, task_id: str):
        with cls._lock:
            cls._queues[task_id] = queue.Queue()

    @classmethod
    def push(cls, task_id: str, event: dict):
        q = cls._queues.get(task_id)
        if q is not None:
            q.put(event)

    @classmethod
    def push_done(cls, task_id: str):
        q = cls._queues.get(task_id)
        if q is not None:
            q.put(DONE)

    @classmethod
    def get_queue(cls, task_id: str):
        return cls._queues.get(task_id)

    @classmethod
    def remove(cls, task_id: str):
        with cls._lock:
            cls._queues.pop(task_id, None)
