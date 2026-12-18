"""Enumerate HID interfaces for a VID/PID and print their capabilities (read-only)."""
import ctypes, ctypes.wintypes as wt, sys, uuid
hid=ctypes.WinDLL('hid'); setupapi=ctypes.WinDLL('setupapi'); k32=ctypes.WinDLL('kernel32',use_last_error=True)
class GUID(ctypes.Structure): _fields_=[('d1',wt.DWORD),('d2',wt.WORD),('d3',wt.WORD),('d4',ctypes.c_ubyte*8)]
class SP_DEVICE_INTERFACE_DATA(ctypes.Structure): _fields_=[('cbSize',wt.DWORD),('guid',GUID),('flags',wt.DWORD),('rsv',ctypes.c_void_p)]
class HIDD_ATTRIBUTES(ctypes.Structure): _fields_=[('Size',wt.ULONG),('VendorID',wt.USHORT),('ProductID',wt.USHORT),('VersionNumber',wt.USHORT)]
class HIDP_CAPS(ctypes.Structure): _fields_=[('Usage',wt.USHORT),('UsagePage',wt.USHORT),('InputReportByteLength',wt.USHORT),('OutputReportByteLength',wt.USHORT),('FeatureReportByteLength',wt.USHORT),('Reserved',wt.USHORT*17),('NumberLinkCollectionNodes',wt.USHORT),('NumberInputButtonCaps',wt.USHORT),('NumberInputValueCaps',wt.USHORT),('NumberInputDataIndices',wt.USHORT),('NumberOutputButtonCaps',wt.USHORT),('NumberOutputValueCaps',wt.USHORT),('NumberOutputDataIndices',wt.USHORT),('NumberFeatureButtonCaps',wt.USHORT),('NumberFeatureValueCaps',wt.USHORT),('NumberFeatureDataIndices',wt.USHORT)]
class HIDP_VALUE_CAPS(ctypes.Structure): _fields_=[('UsagePage',wt.USHORT),('ReportID',ctypes.c_ubyte),('IsAlias',ctypes.c_ubyte),('BitField',wt.USHORT),('LinkCollection',wt.USHORT),('LinkUsage',wt.USHORT),('LinkUsagePage',wt.USHORT),('IsRange',ctypes.c_ubyte),('IsStringRange',ctypes.c_ubyte),('IsDesignatorRange',ctypes.c_ubyte),('IsAbsolute',ctypes.c_ubyte),('HasNull',ctypes.c_ubyte),('Reserved',ctypes.c_ubyte),('BitSize',wt.USHORT),('ReportCount',wt.USHORT),('Reserved2',wt.USHORT*5),('UnitsExp',wt.ULONG),('Units',wt.ULONG),('LogicalMin',wt.LONG),('LogicalMax',wt.LONG),('PhysicalMin',wt.LONG),('PhysicalMax',wt.LONG),('UsageMin',wt.USHORT),('UsageMax',wt.USHORT),('r',wt.USHORT*6)]
def enum(vid,pid):
    g=GUID(); hid.HidD_GetHidGuid(ctypes.byref(g))
    setupapi.SetupDiGetClassDevsW.restype=ctypes.c_void_p
    h=setupapi.SetupDiGetClassDevsW(ctypes.byref(g),None,None,0x12)
    i=0; out=[]
    while True:
        d=SP_DEVICE_INTERFACE_DATA(); d.cbSize=ctypes.sizeof(d)
        if not setupapi.SetupDiEnumDeviceInterfaces(ctypes.c_void_p(h),None,ctypes.byref(g),i,ctypes.byref(d)): break
        i+=1; need=wt.DWORD()
        setupapi.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(h),ctypes.byref(d),None,0,ctypes.byref(need),None)
        buf=ctypes.create_string_buffer(need.value); ctypes.cast(buf,ctypes.POINTER(wt.DWORD))[0]=8 if ctypes.sizeof(ctypes.c_void_p)==8 else 6
        setupapi.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(h),ctypes.byref(d),buf,need,None,None)
        path=ctypes.wstring_at(ctypes.addressof(buf)+4)
        if f'vid_{vid:04x}&pid_{pid:04x}' in path.lower(): out.append(path)
    return out
k32.CreateFileW.restype=ctypes.c_void_p
for p in enum(0x1a2c,0xb58e):
    hd=k32.CreateFileW(p,0,3,None,3,0,None)  # access 0: query only
    if hd in (None,ctypes.c_void_p(-1).value): print(p,'open failed',ctypes.get_last_error()); continue
    pp=ctypes.c_void_p(); hid.HidD_GetPreparsedData(ctypes.c_void_p(hd),ctypes.byref(pp)); c=HIDP_CAPS(); hid.HidP_GetCaps(pp,ctypes.byref(c))
    print(p); print(f'  usage page 0x{c.UsagePage:04x} usage 0x{c.Usage:04x} in={c.InputReportByteLength} out={c.OutputReportByteLength} feat={c.FeatureReportByteLength}')
    for kind,n,name in ((0,c.NumberInputValueCaps,'in'),(1,c.NumberOutputValueCaps,'out'),(2,c.NumberFeatureValueCaps,'feat')):
        if n:
            arr=(HIDP_VALUE_CAPS*n)(); ln=wt.USHORT(n); hid.HidP_GetValueCaps(kind,arr,ctypes.byref(ln),pp)
            for v in arr[:ln.value]: print(f'   {name} valuecap reportid={v.ReportID} page=0x{v.UsagePage:04x} bits={v.BitSize}x{v.ReportCount}')
    hid.HidD_FreePreparsedData(pp); k32.CloseHandle(ctypes.c_void_p(hd))
