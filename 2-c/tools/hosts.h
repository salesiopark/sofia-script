/* The test hosts of tools/sofia.c (hosts.c). */
#ifndef HOSTS_H
#define HOSTS_H

#include "sofia.h"

/* Registers host `name`: none, console, fake, native, physics, regress, api. SF_OK, the failing
   registration's code, or -1 for an unknown name. */
int host_setup(sf_State *S, const char *name);

/* The same registrations one call at a time (tests/test_load.c): how many host `name` makes (-1: no such
   host), and call k. */
int host_steps(const char *name);
int host_step(sf_State *S, const char *name, int k);

/* After the program: the host's own run (the fake host's frames). SF_OK, or SF_ERROR with *msg the
   message (good until the next call into the state). */
int host_run(sf_State *S, const char **msg, size_t *len);

/* The host's log lines (the fake host: its texts and object count), each with '\n'. */
void host_log(sf_State *S, sf_Write w, void *ud);

/* Gives back what the host keeps (its references, its C arrays). */
void host_end(sf_State *S);

#endif
