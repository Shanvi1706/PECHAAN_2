import os
import sys
import ctypes
import ctypes.wintypes
import logging

_log = logging.getLogger('onnxruntime_preload')

if getattr(sys, 'frozen', False) and sys.platform == 'win32':
    _meipass = getattr(sys, '_MEIPASS', '')
    if _meipass:
        try:
            _data_dir = os.getenv('PEHCHAN_DATA_DIR', os.path.expanduser('~'))
            _fh = logging.FileHandler(os.path.join(_data_dir, 'onnxruntime_preload.log'), mode='w')
            _fh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
            _log.addHandler(_fh)
            _log.setLevel(logging.DEBUG)
        except Exception:
            pass

        # Add all known DLL directories to PATH so Windows can resolve
        # dependencies (CUDA, cuDNN, etc.) when onnxruntime.dll loads.
        for _d in (_meipass, os.path.join(_meipass, 'onnxruntime'),
                   os.path.join(_meipass, 'onnxruntime', 'capi'),
                   os.path.join(_meipass, 'nvidia', 'cuda_runtime', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'cublas', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'cudnn', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'cufft', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'cusolver', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'cusparse', 'bin'),
                   os.path.join(_meipass, 'nvidia', 'nvjitlink', 'bin')):
            if os.path.isdir(_d):
                os.environ['PATH'] = _d + os.pathsep + os.environ.get('PATH', '')

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.LoadLibraryExW.restype = ctypes.wintypes.HMODULE
        kernel32.LoadLibraryExW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.HANDLE, ctypes.wintypes.DWORD]
        _LOAD_LIB_SEARCH_DLL_LOAD_DIR = 0x00000100

        # Preload CUDA runtime DLLs in dependency order so onnxruntime can
        # find them at session creation time.
        _cuda_dlls = [
            'cudart64_12.dll',
            'cublas64_12.dll',
            'cublasLt64_12.dll',
            'cudnn64_9.dll',
            'cufft64_12.dll',
            'cusolver64_11.dll',
            'cusparse64_12.dll',
            'nvjitlink64_12.dll',
        ]
        for _dll in _cuda_dlls:
            for _dir in (_meipass, os.path.join(_meipass, 'nvidia', 'cuda_runtime', 'bin'),
                         os.path.join(_meipass, 'nvidia', 'cublas', 'bin'),
                         os.path.join(_meipass, 'nvidia', 'cudnn', 'bin')):
                _path = os.path.join(_dir, _dll)
                if os.path.isfile(_path):
                    try:
                        _h = kernel32.LoadLibraryExW(_path, None, _LOAD_LIB_SEARCH_DLL_LOAD_DIR)
                        if _h:
                            _log.info('%s loaded OK at %s', _dll, hex(_h))
                        else:
                            _log.warning('%s LoadLibraryExW failed: err=%d', _dll, ctypes.get_last_error())
                    except Exception as exc:
                        _log.warning('%s load error: %s', _dll, exc)
                    break

        # Now load onnxruntime itself
        _capi = os.path.join(_meipass, 'onnxruntime', 'capi')
        _ort = os.path.join(_capi, 'onnxruntime.dll')
        _pyd = os.path.join(_capi, 'onnxruntime_pybind11_state.pyd')

        _hdll = kernel32.LoadLibraryExW(_ort, None, 0x00000008)
        if _hdll:
            _log.info('onnxruntime.dll OK at %s', hex(_hdll))
            _hpyd = kernel32.LoadLibraryExW(_pyd, None, 0x00000008)
            if _hpyd:
                _log.info('PYD OK at %s', hex(_hpyd))
        else:
            _log.error('onnxruntime.dll FAILED: err=%d', ctypes.get_last_error())
