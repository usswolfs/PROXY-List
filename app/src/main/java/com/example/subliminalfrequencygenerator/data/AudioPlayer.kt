package com.example.subliminalfrequencygenerator.data

import android.content.Context
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.audio.AudioProcessor
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.audio.SonicAudioProcessor

class AudioPlayer(private val context: Context) {

    private var exoPlayer: ExoPlayer? = null
    private val sonicAudioProcessor = SonicAudioProcessor()

    init {
        val audioProcessors = arrayOf<AudioProcessor>(sonicAudioProcessor)
        val audioSink: AudioSink = DefaultAudioSink.Builder(context)
            .setAudioProcessors(audioProcessors)
            .build()
        val renderersFactory = DefaultRenderersFactory(context)
            .setEnableAudioTrackPlaybackParams(true)

        exoPlayer = ExoPlayer.Builder(context, renderersFactory)
            .setAudioSink(audioSink)
            .build()
    }

    fun play(uri: String) {
        val mediaItem = MediaItem.fromUri(uri)
        exoPlayer?.setMediaItem(mediaItem)
        exoPlayer?.prepare()
        exoPlayer?.play()
    }

    fun pause() {
        exoPlayer?.pause()
    }

    fun stop() {
        exoPlayer?.stop()
    }

    fun release() {
        exoPlayer?.release()
        exoPlayer = null
    }

    fun setSpeed(speed: Float) {
        exoPlayer?.setPlaybackSpeed(speed)
    }

    fun setPitch(pitch: Float) {
        sonicAudioProcessor.setPitch(pitch)
    }

    fun addListener(listener: Player.Listener) {
        exoPlayer?.addListener(listener)
    }

    fun removeListener(listener: Player.Listener) {
        exoPlayer?.removeListener(listener)
    }
}
