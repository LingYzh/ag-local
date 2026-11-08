// Native helper tests only. Including the implementations keeps these checks
// on the actual admission functions without launching a game or fixture child.
#ifdef TEST_ADAPTER_PATHS
#include "adapter.cpp"
#else
#define wmain unused_broker_entry
#include "broker.cpp"
#undef wmain
#endif

int wmain(int argc,wchar_t** argv){
 if(argc!=2)return 1;std::wstring root=argv[1],missing=root+L"\\not-created\\game";
#ifdef TEST_ADAPTER_PATHS
 if(!existingDirectory(root.c_str())||existingDirectory(missing.c_str())||!existingDirectory(missing.c_str(),true))return 2;
 if(existingDirectory((root+L"\\..\\unrelated").c_str(),true)||existingDirectory((root+L"\\ordinary-file\\child").c_str(),true))return 3;
#else
 try{plain(root,true);plain(missing,true,true);}catch(...){return 2;}
 bool rejected=false;try{plain(missing,true);}catch(...){rejected=true;}if(!rejected)return 3;
 rejected=false;try{plain(root+L"\\ordinary-file\\child",true,true);}catch(...){rejected=true;}if(!rejected)return 4;
 const std::wstring id=L"fd45c4f1-7c53-4885-857e-ae2457a9a90f",key=L"Software\\AGLocalAdapterTests\\"+id+L"\\private";
 auto current=sid(GetCurrentProcess());HANDLE first=createStateLease(current,key,nullptr);
 rejected=false;try{HANDLE duplicate=createStateLease(current,key,nullptr);CloseHandle(duplicate);}catch(...){rejected=true;}
 if(!rejected){CloseHandle(first);return 5;}CloseHandle(first);
 HANDLE again=createStateLease(current,key,nullptr);CloseHandle(again);
#endif
 std::puts("native absent-path and ownership checks passed; no child launched");return 0;
}
