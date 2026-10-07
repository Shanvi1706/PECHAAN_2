"""
Production entry point for the bundled (PyInstaller) Pehchan backend.
"""
import os
import sys
import logging
import multiprocessing

if getattr(sys, 'frozen', False) and sys.platform == 'win32':
    _meipass = getattr(sys, '_MEIPASS', '')
    if _meipass:
        _capi = os.path.join(_meipass, 'onnxruntime', 'capi')
        _extra_paths = []
        for _d in (_capi, _meipass, os.path.join(_meipass, 'onnxruntime')):
            if os.path.isdir(_d):
                _extra_paths.append(_d)
        os.environ['PATH'] = os.pathsep.join(_extra_paths) + os.pathsep + os.environ.get('PATH', '')


def main() -> None:
    multiprocessing.freeze_support()
    import traceback

    _data_dir = os.getenv('PEHCHAN_DATA_DIR', os.path.expanduser('~'))
    os.makedirs(_data_dir, exist_ok=True)
    _log_path = os.path.join(_data_dir, 'pehchan-backend.log')
    _fh = logging.FileHandler(_log_path, mode='w', encoding='utf-8')
    _fh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
    logging.getLogger().addHandler(_fh)
    logging.getLogger().setLevel(logging.DEBUG)

    # Also redirect stdout/stderr to a console file for crash visibility
    _console_log = os.path.join(_data_dir, 'pehchan-console.log')
    _cf = open(_console_log, 'w', encoding='utf-8')
    sys.stdout = _cf
    sys.stderr = _cf

    _log = logging.getLogger('run_server')

    _print = lambda *a, **kw: print(*a, **kw, flush=True)

    try:
        _print('=== main() started ===')
        _log.info('main started')

        _print('importing onnxruntime...')
        _log.info('importing onnxruntime...')

        import threading, time
        _result = []
        def _do_import():
            try:
                import onnxruntime
                _result.append(('ok', onnxruntime.__version__))
            except Exception as _e:
                _result.append(('err', str(_e)))
        _t = threading.Thread(target=_do_import, daemon=True)
        _t.start()
        _t.join(60)
        if not _result:
            _print('TIMEOUT - import hung for 60s')
            _log.error('TIMEOUT - import hung')
            sys.exit(2)
        _status, _msg = _result[0]
        if _status == 'ok':
            _print(f'onnxruntime {_msg} OK')
            _log.info('onnxruntime imported OK')
        else:
            raise ImportError(_msg)

        _print('importing uvicorn, backend...')
        import uvicorn
        from backend.main import app
        from backend.config import logger, DATA_DIR, RESOURCE_DIR

        port = int(os.getenv('PORT', '8000'))
        host = os.getenv('HOST', '127.0.0.1')

        logger.info(f'[run_server] resource_dir={RESOURCE_DIR}')
        logger.info(f'[run_server] data_dir={DATA_DIR}')
        logger.info(f'[run_server] starting uvicorn on http://{host}:{port}')
        _print(f'starting uvicorn on http://{host}:{port}')

        uvicorn.run(app, host=host, port=port, reload=False, log_config=None,
                    workers=1, access_log=False)
    except Exception:
        _print('!!! EXCEPTION !!!')
        traceback.print_exc()
        logging.getLogger('run_server').exception('Fatal startup error')
        sys.exit(3)


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
