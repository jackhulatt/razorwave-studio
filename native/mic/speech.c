// SPDX-License-Identifier: GPL-2.0-or-later
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <obs-module.h>
#include "gate.h"

OBS_DECLARE_MODULE()
MODULE_EXPORT const char *obs_module_description(void) {
    return "Speech detection and parallel RNNoise for a 48 kHz mono microphone";
}

typedef struct {
    Gate *g;
    HANDLE mapping;
    volatile LONG *meter;
} Filter;
static const char *gate_name(void *unused) { (void)unused;return "Razorwave - Speech gate"; }
static const struct {const char *id,*label; int lo,hi,step,value;} options[]={
    {"mix","Denoised audio (%)",0,100,1,30},
    {"threshold","Speech probability (%) - 0 bypasses gate",0,99,1,45},
    {"lookahead","Lookahead (ms)",10,50,10,30},
    {"hold","Hold (ms)",0,250,10,50},
    {"fade","Fade out (ms)",10,300,10,100},
    {"floor_db","Closed level (dB) - minus 100 mutes",-100,0,1,-100}
};
#define COUNT (sizeof(options)/sizeof(options[0]))
static obs_properties_t *controls(void *unused) {
    (void)unused;
    obs_properties_t *props=obs_properties_create();
    for(size_t i=0;i<COUNT;i++)
        obs_properties_add_float_slider(props,options[i].id,options[i].label,
            options[i].lo,options[i].hi,options[i].step);
    return props;
}
static void defaults(obs_data_t *s) {
    for(size_t i=0;i<COUNT;i++) obs_data_set_default_double(s,options[i].id,options[i].value);
}
static void adjust(void *data,obs_data_t *s) {
    int v[COUNT];
    for(size_t i=0;i<COUNT;i++)
        v[i]=(int)fmin(options[i].hi,fmax(options[i].lo,obs_data_get_double(s,options[i].id)));
    configure(((Filter*)data)->g,v[0],v[1],v[2],v[3],v[4],v[5]);
}
static void *make(obs_data_t *s,obs_source_t *source) {
    (void)source;
    Filter *f=calloc(1,sizeof(*f));
    if(!f) return NULL;
    f->g=gate_new();
    if(!f->g){free(f);return NULL;}
    adjust(f,s);
    // Session-local meter only. No audio crosses this interface.
    f->mapping=CreateFileMappingW(INVALID_HANDLE_VALUE,NULL,PAGE_READWRITE,0,8,
                                  L"Local\\RazorwaveSpeechMeterV1");
    if(f->mapping) f->meter=MapViewOfFile(f->mapping,FILE_MAP_WRITE,0,0,8);
    return f;
}
static void destroy(void *data) {
    Filter *f=data;
    if(f->meter) UnmapViewOfFile((const void*)f->meter);
    if(f->mapping) CloseHandle(f->mapping);
    gate_free(f->g);
    free(f);
}
static struct obs_audio_data *audio(void *data,struct obs_audio_data *a) {
    Filter *f=data;
    audio_t *mix=obs_get_audio();
    if(!mix || !a || !a->data[0] || audio_output_get_sample_rate(mix)!=48000) return a;
    size_t channels=audio_output_get_channels(mix);
    if(channels!=1 && channels!=2) return a;
    gate_audio(f->g,(float*)a->data[0],channels==2?(float*)a->data[1]:NULL,a->frames);
    if(f->meter){
        InterlockedExchange(f->meter,(LONG)(100*f->g->probability[0]+.5f));
        InterlockedExchange(f->meter+1,(LONG)GetTickCount());
    }
    return a;
}
bool obs_module_load(void) {
    // Initialise RNNoise's shared FFT tables before any audio threads run.
    Gate *warm=gate_new();
    if(!warm) return false;
    configure(warm,30,45,30,50,100,-100);
    analyse(warm);
    gate_free(warm);
    struct obs_source_info info={
        .id="razorwave_speech", .type=OBS_SOURCE_TYPE_FILTER, .output_flags=OBS_SOURCE_AUDIO,
        .get_name=gate_name, .create=make, .destroy=destroy, .update=adjust,
        .get_defaults=defaults,.get_properties=controls,.filter_audio=audio
    };
    obs_register_source(&info);
    return true;
}
