"""Mission Control HTTP + SSE server and ROS 2 bridge for the Smart Factory Digital Twin."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import threading
import time
from urllib.parse import parse_qs, urlparse

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Float64, String
from std_srvs.srv import SetBool

from battery_swarm.core.energy import BAYS_PER_BASE, bay_point
from battery_swarm.core.factory import EF_CATALOG, FACTORY_HUB_OFFSETS, PARTS
from battery_swarm.core.tasks import KINDS
from battery_swarm.core.warehouse import HUB_STALL_OFFSETS, Rect, WarehouseMap
from battery_swarm.ros_params import load_config
from swarm_interfaces.msg import BatteryOverride, SwarmEvent, SwarmState
from swarm_interfaces.srv import AddTask, ExplainTask


def _html_path() -> str:
    dev_mount = '/ws/src/battery_swarm/battery_swarm/web/index.html'
    if os.path.exists(dev_mount):
        return dev_mount
    here = os.path.join(os.path.dirname(__file__), 'web', 'index.html')
    if os.path.exists(here):
        return here
    from ament_index_python.packages import get_package_share_directory
    return os.path.join(get_package_share_directory('battery_swarm'), 'web', 'index.html')


class DashboardNode(Node):
    def __init__(self):
        super().__init__('dashboard_node')
        self.declare_parameter('port', 8080)
        self.declare_parameter('sim_speed', 1.0)
        cfg, bases = load_config(self)
        self.cfg = cfg
        self.bases = bases
        mode = int(round(cfg.warehouse_layout))
        self.warehouse = WarehouseMap(
            cfg.map_width, cfg.map_height, cfg.robot_radius,
            structured=(mode > 0), mode=mode,
            one_way=(cfg.one_way_aisles > 0))

        self.state = None
        self.state_seq = 0
        self.state_cond = threading.Condition()
        self.events = deque(maxlen=140)
        self.history = deque(maxlen=240)
        self._last_sample = 0.0
        self.lock = threading.Lock()
        self.kinds = [dict(name=k.name, label=k.label, work_time=k.work_time,
                           two_point=k.two_point, energy=list(k.work_energy))
                      for k in KINDS.values()]
        self.limits = dict(low=cfg.low_battery_return, reserve=cfg.reserve,
                           floor=cfg.safety_floor, resume=cfg.resume_charge)
        self.static_layout = self.warehouse.to_dict()

        self.create_subscription(SwarmState, '/swarm_state', self._on_state, 5)
        self.create_subscription(SwarmEvent, '/swarm_events', self._on_event, 50)
        self.battery_pub = self.create_publisher(BatteryOverride, '/set_battery', 30)
        self.cmd_pub = self.create_publisher(String, '/swarm_cmd', 20)
        self.add_task_cli = self.create_client(AddTask, 'add_task')
        self.autogen_cli = self.create_client(SetBool, 'set_auto_gen')
        self.explain_cli = self.create_client(ExplainTask, 'explain_task')
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.speed_pub = self.create_publisher(Float64, '/sim_speed', latched)
        self.set_speed(float(self.get_parameter('sim_speed').value))

    def _sync_blockades(self, raw_blk: list) -> None:
        cur = [(b.id, b.x, b.y, b.w, b.h) for b in self.warehouse.blockades]
        nxt = [(str(b['id']), float(b['x']), float(b['y']), float(b['w']), float(b['h'])) for b in raw_blk]
        if cur != nxt:
            self.warehouse.set_blockades([
                Rect(str(b['id']), float(b['x']), float(b['y']), float(b['w']), float(b['h']),
                     'blockade', str(b.get('label') or 'Blockade'))
                for b in raw_blk
            ])

    def _route_pts(self, ax: float, ay: float, bx: float, by: float, emergency: bool = False) -> list:
        if not self.warehouse.obstacles:
            return [[round(bx, 1), round(by, 1)]]
        _, wps = self.warehouse.route(ax, ay, bx, by, emergency=emergency)
        return [[round(wx, 1), round(wy, 1)] for wx, wy in wps]

    def _bays_count(self) -> int:
        if self.warehouse.factory_mode:
            return len(FACTORY_HUB_OFFSETS)
        return len(HUB_STALL_OFFSETS) if self.warehouse.structured else BAYS_PER_BASE

    def _nearest_active_bay(self, x: float, y: float, bases_msg) -> tuple:
        structured = self.warehouse.structured
        fmode = self.warehouse.factory_mode
        n_bays = self._bays_count()
        online = [b for b in bases_msg if not b.disabled] or list(bases_msg)
        if not online:
            return None
        best_b = min(online, key=lambda b: math.hypot(b.x - x, b.y - y))
        best_p, bd = (best_b.x, best_b.y), float('inf')
        for i in range(1, n_bays + 1):
            px, py = bay_point((best_b.x, best_b.y), i, structured=structured, factory_mode=fmode)
            d = math.hypot(px - x, py - y)
            if d < bd:
                bd = d
                best_p = (px, py)
        return best_p

    def _on_state(self, m: SwarmState):
        rt = {}
        if m.runtime_json:
            try:
                rt = json.loads(m.runtime_json)
            except json.JSONDecodeError:
                rt = {}
        self._sync_blockades(rt.get('blockades') or [])
        cfg_rt = rt.get('cfg') or {}
        if 'one_way_aisles' in cfg_rt:
            self.warehouse.set_one_way(float(cfg_rt['one_way_aisles']) > 0)
        if 'reserve' in cfg_rt:
            self.limits['reserve'] = cfg_rt['reserve']
        if 'safety_floor' in cfg_rt:
            self.limits['floor'] = cfg_rt['safety_floor']

        task_by_id = {t.id: t for t in m.tasks}
        structured = self.warehouse.structured
        fmode = self.warehouse.factory_mode
        n_bays = self._bays_count()

        robots_out = []
        for r in m.robots:
            t = task_by_id.get(r.current_task_id)
            path = []
            return_path = []
            if t is not None:
                tx, ty = (t.dx, t.dy) if (r.carrying and t.has_drop) else (t.x, t.y)
                path = self._route_pts(r.x, r.y, tx, ty)
                end_x, end_y = (t.dx, t.dy) if t.has_drop else (t.x, t.y)
                hb = self._nearest_active_bay(end_x, end_y, m.bases)
                if hb:
                    return_path = self._route_pts(end_x, end_y, hb[0], hb[1])
            elif r.state in ('RETURNING', 'HANDOFF_WAIT'):
                hb = self._nearest_active_bay(r.x, r.y, m.bases)
                if hb:
                    if r.state == 'RETURNING':
                        path = self._route_pts(r.x, r.y, hb[0], hb[1], emergency=(r.battery < 32.0))
                    else:
                        return_path = self._route_pts(r.x, r.y, hb[0], hb[1], emergency=(r.battery < 32.0))

            robots_out.append(dict(
                id=r.id, x=round(r.x, 1), y=round(r.y, 1), battery=round(r.battery, 1),
                state=r.state, workload=r.workload, task=r.current_task_id,
                carrying=r.carrying, eta=round(r.eta, 1),
                progress=round(r.progress, 3), kind=r.task_kind,
                next=r.queued_task_id, drain=round(r.true_drain, 3),
                drain_est=round(r.drain_est, 3), drain_sd=round(r.drain_sd, 3),
                drain_n=r.drain_n,
                ef=r.ef_type or 'any', part=r.part_type or '',
                arm_ext=round(r.arm_ext, 3), arm_angle=round(r.arm_angle, 3),
                tier=r.shelf_tier if r.shelf_tier > 0 else 1,
                strategy=r.strategy or 'STANDBY',
                thought=r.thought or '',
                ret_res=round(r.return_reserve, 1),
                handoffs_self=r.handoffs_triggered,
                volt=round(r.pack_voltage, 2) if r.pack_voltage > 0 else 52.4,
                amp=round(r.pack_current, 1),
                temp=round(r.pack_temp, 1) if r.pack_temp > 0 else 24.0,
                soh=round(r.soh, 1) if r.soh > 0 else 100.0,
                wh=round(r.wh_used, 1),
                regen=round(r.regen_wh, 2),
                wheel_regen=round(r.wheel_regen_wh, 2),
                mast_regen=round(r.mast_regen_wh, 2),
                cphase=r.charge_phase or '',
                path=path, return_path=return_path,
            ))

        tasks_out = []
        for t in m.tasks:
            carry_path = self._route_pts(t.x, t.y, t.dx, t.dy) if t.has_drop else []
            tasks_out.append(dict(
                id=t.id, x=round(t.x, 1), y=round(t.y, 1), priority=t.priority,
                status=t.status, work_cost=round(t.work_cost, 1),
                est=round(t.est_energy, 1), robot=t.assigned_to, kind=t.kind or 'pick',
                dx=round(t.dx, 1) if t.has_drop else None,
                dy=round(t.dy, 1) if t.has_drop else None,
                work_time=round(t.work_time, 1), handoffs=t.handoffs,
                relocated=t.relocated, root=t.root, leg=t.leg, legs=t.legs,
                from_label=t.from_label, to_label=t.to_label,
                ef=t.ef_required, part=t.part_type,
                tier=t.shelf_tier if t.shelf_tier > 0 else 1,
                rx=round(t.rack_x, 1) if t.rack_x else None,
                ry=round(t.rack_y, 1) if t.rack_y else None,
                carry_path=carry_path,
            ))

        bases_out = []
        for b in m.bases:
            bays = []
            for i in range(1, n_bays + 1):
                bx, by = bay_point((b.x, b.y), i, structured=structured, factory_mode=fmode)
                occ = sum(1 for r in m.robots
                          if r.state in ('CHARGING', 'IDLE') and math.hypot(r.x - bx, r.y - by) <= 14.0)
                bays.append(dict(id=i, x=round(bx, 1), y=round(by, 1),
                                 active=(i <= b.active_chargers), occupied=bool(occ)))
            charging_here = sum(1 for r in m.robots
                                if r.state == 'CHARGING' and math.hypot(r.x - b.x, r.y - b.y) <= 130.0)
            returning_here = sum(1 for r in m.robots
                                 if r.state == 'RETURNING' and math.hypot(r.x - b.x, r.y - b.y) <= 250.0)
            bases_out.append(dict(
                id=b.id, x=b.x, y=b.y, disabled=b.disabled,
                active_chargers=b.active_chargers,
                charging_count=charging_here, returning_count=returning_here,
                bays=bays,
            ))

        fac_info = rt.get('factory') or {}
        bms_info = rt.get('bms') or {}
        snap = {
            'ts': m.stamp.sec + m.stamp.nanosec * 1e-9,
            'robots': robots_out,
            'tasks': tasks_out,
            'bases': bases_out,
            'stats': dict(
                fleet=m.fleet_size, active=m.active_tasks, completed=m.completed_count,
                handoffs=m.handoff_count, relays=m.relay_count,
                avg_battery=round(m.avg_battery, 1),
                auto_gen=m.auto_gen, speed=round(m.sim_speed, 2),
                assembled=fac_info.get('units_assembled', 0),
                shipped=fac_info.get('units_shipped', 0),
            ),
            'runtime': rt,
        }
        now = time.monotonic()
        working_n = sum(1 for r in m.robots if r.state in ('EXECUTING', 'WORKING', 'HANDOFF_WAIT'))
        carrying_n = sum(1 for r in m.robots if r.state == 'CARRYING')
        charging_n = sum(1 for r in m.robots if r.state in ('CHARGING', 'RETURNING'))
        idle_n = sum(1 for r in m.robots if r.state == 'IDLE')
        dead_n = sum(1 for r in m.robots if r.state == 'DEAD')

        with self.lock:
            self.state = snap
            if now - self._last_sample >= 1.0:
                self._last_sample = now
                self.history.append(dict(
                    t=round(now, 1), completed=m.completed_count,
                    assembled=fac_info.get('units_assembled', 0),
                    battery=round(m.avg_battery, 1),
                    grid_kw=bms_info.get('grid_kw', 0.0),
                    temp=bms_info.get('mean_temp', 24.0),
                    regen=bms_info.get('regen_wh', 0.0),
                    handoffs=m.handoff_count, relays=m.relay_count,
                    open=m.active_tasks,
                    working=working_n, carrying=carrying_n,
                    charging=charging_n, idle=idle_n, dead=dead_n,
                ))
        with self.state_cond:
            self.state_seq += 1
            self.state_cond.notify_all()

    def _on_event(self, m: SwarmEvent):
        if m.kind == 'completed':
            return
        with self.lock:
            self.events.appendleft({
                't': time.strftime('%H:%M:%S', time.localtime(m.stamp.sec)),
                'ts': m.stamp.sec + m.stamp.nanosec * 1e-9,
                'kind': m.kind, 'robot': m.robot_id, 'task': m.task_id,
                'text': m.text,
            })

    def snapshot(self, include_static: bool = True):
        with self.lock:
            base = self.state or {'robots': [], 'tasks': [], 'bases': [], 'stats': {}, 'runtime': {}}
            out = {
                **base,
                'events': list(self.events),
                'history': list(self.history),
                'limits': dict(self.limits),
                'blockades': [
                    dict(id=b.id, x=b.x, y=b.y, w=b.w, h=b.h, kind=b.kind, label=b.label)
                    for b in self.warehouse.blockades
                ],
            }
            if include_static:
                out['kinds'] = self.kinds
                out['warehouse'] = self.static_layout
                out['ef_catalog'] = EF_CATALOG
                out['parts_catalog'] = PARTS
            return out

    def _call(self, client, req, timeout=2.0):
        if not client.wait_for_service(timeout_sec=timeout):
            return None
        done = threading.Event()
        box = {}

        def cb(fut):
            box['r'] = fut.result()
            done.set()
        client.call_async(req).add_done_callback(cb)
        return box.get('r') if done.wait(timeout) else None

    def add_task(self, x, y, priority, work_cost=0.0, kind='pick', dx=None, dy=None,
                 ef_required='', part_type='', shelf_tier=1):
        has_drop = dx is not None and dy is not None
        req = AddTask.Request(
            x=float(x), y=float(y), priority=int(priority),
            work_cost=float(work_cost or 0.0), kind=str(kind or 'pick'),
            has_drop=has_drop, dx=float(dx) if has_drop else 0.0,
            dy=float(dy) if has_drop else 0.0,
            ef_required=str(ef_required or ''),
            part_type=str(part_type or ''),
            shelf_tier=int(shelf_tier or 1))
        res = self._call(self.add_task_cli, req)
        return {'ok': bool(res and res.success), 'task_id': res.task_id if res else -1,
                'message': res.message if res else 'allocator not reachable'}

    def explain_task(self, task_id: int):
        res = self._call(self.explain_cli, ExplainTask.Request(task_id=int(task_id)))
        if res and res.success:
            try:
                return {'ok': True, 'explanation': json.loads(res.json)}
            except json.JSONDecodeError:
                pass
        return {'ok': False, 'explanation': None}

    def set_autogen(self, enabled):
        res = self._call(self.autogen_cli, SetBool.Request(data=bool(enabled)))
        return {'ok': bool(res and res.success)}

    def set_speed(self, speed):
        self.speed_pub.publish(Float64(data=max(0.1, min(20.0, float(speed)))))
        return {'ok': True}

    def set_battery(self, robot_id, battery):
        self.battery_pub.publish(BatteryOverride(robot_id=int(robot_id), battery=float(battery)))
        return {'ok': True}

    def send_control(self, body: dict):
        self.cmd_pub.publish(String(data=json.dumps(body)))
        return {'ok': True}


def make_handler(node: DashboardNode):
    html_file = _html_path()
    cache = {'mtime': 0.0, 'bytes': b''}
    cache_lock = threading.Lock()

    def get_page() -> bytes:
        with cache_lock:
            try:
                mt = os.path.getmtime(html_file)
                if mt != cache['mtime'] or not cache['bytes']:
                    with open(html_file, 'rb') as f:
                        cache['bytes'] = f.read()
                    cache['mtime'] = mt
            except OSError:
                pass
            return cache['bytes']

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def _send(self, code, body, ctype='application/json'):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            p = parsed.path
            if p == '/api/state':
                self._send(200, json.dumps(node.snapshot(include_static=True)).encode())
            elif p == '/api/explain':
                qs = parse_qs(parsed.query)
                tid = int((qs.get('task_id') or ['0'])[0])
                self._send(200, json.dumps(node.explain_task(tid)).encode())
            elif p == '/api/stream':
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
                self.send_header('Cache-Control', 'no-cache')
                self.send_header('Connection', 'keep-alive')
                self.end_headers()
                last_seq = -1
                first = True
                try:
                    while rclpy.ok():
                        with node.state_cond:
                            if node.state_seq == last_seq:
                                node.state_cond.wait(timeout=1.0)
                            cur_seq = node.state_seq
                        if cur_seq == last_seq and not first:
                            self.wfile.write(b': keepalive\n\n')
                            self.wfile.flush()
                            continue
                        last_seq = cur_seq
                        payload = json.dumps(node.snapshot(include_static=first)).encode()
                        first = False
                        self.wfile.write(b'data: ' + payload + b'\n\n')
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
            elif p in ('/', '/index.html'):
                self._send(200, get_page(), 'text/html; charset=utf-8')
            else:
                self._send(404, b'{}')

        def do_POST(self):
            try:
                n = int(self.headers.get('Content-Length', 0))
                body = json.loads(self.rfile.read(n) or b'{}')
                if self.path == '/api/task':
                    out = node.add_task(
                        body['x'], body['y'], body.get('priority', 3),
                        body.get('work_cost', 0), body.get('kind', 'transport'),
                        body.get('dx'), body.get('dy'),
                        body.get('ef_required', ''), body.get('part_type', ''),
                        body.get('shelf_tier', 1))
                elif self.path == '/api/battery':
                    out = node.set_battery(body['robot_id'], body['battery'])
                elif self.path == '/api/speed':
                    out = node.set_speed(body['speed'])
                elif self.path == '/api/autogen':
                    out = node.set_autogen(body['enabled'])
                elif self.path == '/api/control':
                    out = node.send_control(body)
                else:
                    return self._send(404, b'{}')
                self._send(200, json.dumps(out).encode())
            except (KeyError, ValueError) as e:
                self._send(400, json.dumps({'error': str(e)}).encode())

    return Handler


def main(args=None):
    rclpy.init(args=args)
    node = DashboardNode()
    port = int(node.get_parameter('port').value)
    server = ThreadingHTTPServer(('0.0.0.0', port), make_handler(node))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    node.get_logger().info(f'dashboard on http://localhost:{port}')
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        node.destroy_node()
        rclpy.shutdown()
