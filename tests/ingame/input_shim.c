#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
/* command file lines: k <scancode> <sym> | m <x> <y> | b <button> | t <text> */
static uint8_t q[256][128]; static int head, tail, mx, my, wait_;
static void push(const void*e,size_t n){memset(q[tail%256],0,128);memcpy(q[tail%256],e,n);tail++;}
static void load(void){
  const char*p=getenv("SHIM_CMDS"); char line[128]; FILE*f=p?fopen(p,"r"):0; if(!f)return;
  while(fgets(line,sizeof line,f)){int a=0,b=0;
    if(line[0]=='k'){sscanf(line+1,"%d %d",&a,&b);
      for(int up=0;up<2;up++){uint32_t e[8]={up?0x301:0x300,0,1,0,a,b,0,0};((uint8_t*)&e[3])[0]=!up;push(e,sizeof e);}}
    if(line[0]=='t'){char e[128]={0};uint32_t h[3]={0x303,0,1};memcpy(e,h,12);line[strcspn(line,"\n")]=0;
      strncpy(e+12,line+2,31);push(e,sizeof e);}
    if(line[0]=='m'){sscanf(line+1,"%d %d",&mx,&my);int32_t e[9]={0x400,0,1,0,0,mx,my,1,1};push(e,sizeof e);}
    if(line[0]=='b'){sscanf(line+1,"%d",&a);for(int up=0;up<2;up++){int32_t e[7]={up?0x402:0x401,0,1,0,0,mx,my};
      uint8_t*u=(uint8_t*)&e[4];u[0]=a;u[1]=!up;u[2]=1;push(e,sizeof e);}}}
  fclose(f);unlink(p);}
int SDL_PollEvent(void*ev){static int(*r)(void*);if(!r)r=dlsym(RTLD_NEXT,"SDL_PollEvent");
  if(head==tail)load();
  if(head<tail&&!wait_){if(ev){memcpy(ev,q[head%256],56);head++;wait_=1;}return 1;} /* one event per frame */
  int n=r(ev);if(!n)wait_=0;return n;}
