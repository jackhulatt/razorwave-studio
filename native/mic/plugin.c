// SPDX-License-Identifier: GPL-2.0-or-later
#include <obs-module.h>
#include "processor.h"

OBS_DECLARE_MODULE()
MODULE_EXPORT const char *obs_module_description(void) {
    return "Razorwave Studio microphone filters for Scarlett Solo at 48 kHz";
}
static const char *clean_name(void *unused) { (void)unused; return "Razorwave - Keys and low cut"; }
static const char *voice_name(void *unused) { (void)unused; return "Razorwave - De-esser"; }
static void defaults(obs_data_t *s) { obs_data_set_default_double(s,"strength",100); }
static void adjust(void *data,obs_data_t *s) {
    Processor *p=data;
    atomic_store(&p->amount,(int)fmin(100,fmax(0,obs_data_get_double(s,"strength"))));
}
static obs_properties_t *controls(void *unused) {
    (void)unused;
    obs_properties_t *props=obs_properties_create();
    obs_properties_add_float_slider(props,"strength","Reduction (%)",0,100,1);
    return props;
}
static void *make(int speech,obs_data_t *s) {
    Processor *p=init(speech);
    if(p) adjust(p,s);
    return p;
}
static void *clean_create(obs_data_t *s,obs_source_t *source) { (void)source;return make(0,s); }
static void *voice_create(obs_data_t *s,obs_source_t *source) { (void)source;return make(1,s); }
static struct obs_audio_data *audio(void *data,struct obs_audio_data *a) {
    audio_t *mix=obs_get_audio();
    if(!mix || !a || !a->data[0] || audio_output_get_sample_rate(mix)!=48000) return a;
    size_t channels=audio_output_get_channels(mix);
    if(channels==1 || channels==2)
        process(data,(float*)a->data[0],channels==2?(float*)a->data[1]:NULL,a->frames);
    return a;
}
bool obs_module_load(void) {
    struct obs_source_info info={
        .id="razorwave_keys", .type=OBS_SOURCE_TYPE_FILTER, .output_flags=OBS_SOURCE_AUDIO,
        .get_name=clean_name, .create=clean_create, .destroy=free, .update=adjust,
        .get_defaults=defaults,.get_properties=controls,.filter_audio=audio
    };
    obs_register_source(&info);
    info.id="razorwave_deess";
    info.get_name=voice_name;
    info.create=voice_create;
    obs_register_source(&info);
    return true;
}
