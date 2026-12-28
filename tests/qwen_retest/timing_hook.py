# Count only timing and whether local audio was unchanged, never raw samples.
if os.getenv("TEST_STAFF_LOGIN")=="trial1" and os.getenv("LIVEKIT_API_KEY")=="recovery":
    class Timing:
        @staticmethod
        def find_spec(fullname,path,target=None):
            if fullname!="decode_ahead":return None
            spec=loaders.PathFinder.find_spec(fullname,path)
            original=spec.loader.exec_module
            def instrument(module):
                original(module)
                original_local=module._local
                check=module.same_speech
                async def local(*args):
                    start=time.time()
                    try:return await original_local(*args)
                    finally:emit("early",start=start)
                def check_prefix(*args):
                    same=check(*args)
                    emit("unchanged",same=bool(same))
                    return same
                module._local=local
                module.same_speech=check_prefix
            spec.loader.exec_module=instrument
            return spec
    sys.meta_path.insert(0,Timing)
